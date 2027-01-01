import sqlite3,json,hashlib,re
from pathlib import Path
from decimal import Decimal as D
from contextlib import closing
from datetime import datetime,timezone
from adapter import V5,check
from sim import MockHTTP

ROOT=Path(__file__).resolve().parent
SPEC={x['instId']:x for x in json.loads((ROOT.parent/'public.json').read_text())['data']['instruments?instType=SWAP']}
SYMS={s+'-USDT-SWAP' for s in 'BTC ETH SOL XRP DOGE ADA'.split()}
def valid(x):
    return x.is_finite() and x>0

def validate(s,px,n):
    check(s in SYMS,'universe')
    m=SPEC[s]
    check(m['ctType']=='linear' and m['settleCcy']=='USDT' and m['state']=='live'
          and m['ctValCcy']==s.split('-')[0] and D(m['ctMult'])==1,'contract')
    check(valid(n) and valid(px) and px%D(m['tickSz'])==0 and n%D(m['lotSz'])==0,'tick/lot')
    check(D(m['minSz'])<=n<=D(m['maxLmtSz']) and n*px*D(m['ctVal'])<=D(m['maxLmtAmt']),'size')

class Guard:
    def __init__(self,folder,exchange):
        check(type(exchange) is MockHTTP,'simulation only')
        self.api=V5(exchange)
        self.file=Path(folder)/'journal.sqlite'
        self.kill=Path(folder)/'STOP'
        with closing(sqlite3.connect(self.file)) as db:
            db.execute('CREATE TABLE IF NOT EXISTS intent(cid TEXT PRIMARY KEY, payload TEXT, state TEXT, oid TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS risk(id INTEGER PRIMARY KEY, day TEXT, base TEXT, peak TEXT, reason TEXT)')
            db.execute("INSERT OR IGNORE INTO risk VALUES(1,'','10000','10000','')")
            db.commit()

    def stop(self):
        self.kill.touch()
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("UPDATE risk SET reason='manual stop'")
            db.commit()

    def _match(self,p,oid):
        x=self.api.order(p['instId'],p['clOrdId'])
        check(x['ordId'] and (not oid or x['ordId']==oid) and x['state']=='filled'
              and x['side']==p['side'] and D(x['accFillSz'])==D(p['sz'])
              and D(x['sz'])==D(p['sz']) and D(x['px'])==D(p['px']),'order mismatch')
        avg=D(x['avgPx'])
        check(valid(avg) and (avg<=D(p['px']) if p['side']=='buy' else avg>=D(p['px'])),'fill price')
        return x['ordId']

    def _sync(self,db):
        expected={}
        for cid,raw,state,oid in db.execute('SELECT * FROM intent').fetchall():
            p=json.loads(raw)
            check(cid==p['clOrdId'],'journal')
            actual=self._match(p,oid)
            if state=='prepared':
                db.execute("UPDATE intent SET state='filled',oid=? WHERE cid=?",(actual,cid))
            else:
                check(state=='filled','unknown state')
            s=p['instId']
            expected[s]=expected.get(s,D(0))+D(p['sz'])*(1 if p['side']=='buy' else -1)
        pos,eq=self.api.snapshot()
        check(pos=={s:q for s,q in expected.items() if q},'position drift')
        return pos,eq

    def _risk(self,db,pos,eq,marks):
        day,base,peak,reason=db.execute('SELECT day,base,peak,reason FROM risk').fetchone()
        today=datetime.now(timezone.utc).date().isoformat()
        check(day<=today,'clock')
        base=eq if day and today!=day else D(base)
        peak=max(eq,D(peak))
        check(eq>base*D('.97') and eq>peak*D('.88'),'loss limit')
        check(len(pos)<=4,'count')
        gross=D(0)
        for s,q in pos.items():
            mark=D(marks[s])
            check(valid(mark),'mark')
            value=abs(q)*mark*D(SPEC[s]['ctVal'])
            check(value<=eq*D('.35'),'symbol exposure')
            gross+=value
        check(gross<=eq*D('1.25'),'gross exposure')
        db.execute('UPDATE risk SET day=?,base=?,peak=?',(today,str(base),str(peak)))

    def cycle(self,marks,signal=None,*,asof):
        """One process per simulation. No retry or unlock after uncertainty."""
        with closing(sqlite3.connect(self.file,timeout=5)) as db:
            try:
                db.execute('BEGIN IMMEDIATE')
                check(0<=datetime.now(timezone.utc).timestamp()-asof<=30,'stale marks')
                pos,eq=self._sync(db)
                self._risk(db,pos,eq,marks)
                reason=db.execute('SELECT reason FROM risk').fetchone()[0]
                if self.kill.exists() or reason:
                    db.execute("UPDATE risk SET reason=CASE WHEN reason='' THEN 'manual stop' ELSE reason END")
                    db.commit()
                    return 'HALTED'
                if signal is None:
                    db.commit()
                    return 'SYNCED'
                key,s,side,size,limit,reduce=signal
                check(re.fullmatch('[a-zA-Z0-9_-]{1,96}',key) and side in ('buy','sell') and type(reduce) is bool,'intent')
                cid=hashlib.sha256(key.encode()).hexdigest()[:32]
                n,px=D(size),D(limit)
                validate(s,px,n)
                p=dict(instId=s,tdMode='cross',posSide='net',side=side,ordType='limit',
                       sz=format(n,'f'),px=format(px,'f'),reduceOnly=reduce,clOrdId=cid)
                raw=json.dumps(p,sort_keys=True)
                old=db.execute('SELECT payload FROM intent WHERE cid=?',(cid,)).fetchone()
                if old:
                    check(old[0]==raw,'conflicting signal')
                    db.commit()
                    return 'DUPLICATE'
                mark=D(marks[s])
                check(valid(mark) and abs(px/mark-1)<=D('.005'),'price collar')
                signed=n if side=='buy' else -n
                prev=pos.get(s,D(0))
                check((prev*signed<0 and n<=abs(prev)) if reduce else prev*signed>=0,'reduce only')
                future=dict(pos)
                future[s]=prev+signed
                if not future[s]:
                    del future[s]
                self._risk(db,future,eq,{**marks,s:max(mark,px)})
                db.execute("INSERT INTO intent VALUES(?,?,'prepared','')",(cid,raw))
                db.commit()
                db.execute('BEGIN IMMEDIATE')
                check(not self.kill.exists() and not db.execute('SELECT reason FROM risk').fetchone()[0],'stop')
                check(0<=datetime.now(timezone.utc).timestamp()-asof<=30,'stale marks')
                oid=self.api.place(p)
                self._match(p,oid)
                db.execute("UPDATE intent SET state='filled',oid=? WHERE cid=?",(oid,cid))
                pos,eq=self._sync(db)
                self._risk(db,pos,eq,marks)
                db.commit()
                return 'FILLED'
            except Exception as e:
                db.rollback()
                self.kill.touch()
                db.execute("UPDATE risk SET reason=? WHERE reason=''",(type(e).__name__,))
                db.commit()
                raise
