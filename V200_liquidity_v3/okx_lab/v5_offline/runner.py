import sys,pathlib,tempfile,time,re,json,sqlite3,hashlib
from decimal import Decimal as D
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.extend([str(ROOT),str(ROOT.parent/'integrated')])
import app
from wire import Signed,FakeHTTP,check,dump

def positive(v):
    check(type(v) is str and re.fullmatch(r'[0-9]{1,16}(?:\.[0-9]{1,16})?',v) and D(v)>0,'decimal format')
    return D(v)

def validate(p,spec):
    check(set(p)==set('instId tdMode posSide ordType sz px side clOrdId reduceOnly'.split()),'fields')
    s=p['instId'].split('-')[0]
    check(s in spec and p['instId']==s+'-USDT-SWAP' and re.fullmatch('[A-Za-z0-9]{1,32}',p['clOrdId']),'identity')
    check(p['tdMode']=='cross' and p['posSide']=='net' and p['ordType']=='limit' and
          p['side'] in ('buy','sell') and type(p['reduceOnly']) is bool,'order mode')
    ct,lot,mn,tick,mx=map(lambda x:D(str(x)),spec[s])
    qty,px=positive(p['sz']),positive(p['px'])
    check(mn<=qty<=mx and qty%lot==0 and px%tick==0,'precision')

class Orders:
    def __init__(self,client,db,spec,stop):
        check(type(client) is Signed,'mock only')
        self.client,self.db,self.spec,self.stop=client,db,spec,stop
        db.executescript("""
        CREATE TABLE IF NOT EXISTS commands(seq INTEGER PRIMARY KEY,route TEXT,cid TEXT,body TEXT,status TEXT,oid TEXT,request_id TEXT NOT NULL,UNIQUE(route,cid,request_id));
        CREATE TABLE IF NOT EXISTS blocks(reason TEXT);
        """)
        check('request_id' in {r[1] for r in db.execute('PRAGMA table_info(commands)')},'older journal: read-only review required')

    def freeze(self,exc):
        self.stop.touch()
        with self.db:
            self.db.execute('INSERT INTO blocks VALUES(?)',(type(exc).__name__,))

    def enabled(self):
        check(not self.stop.exists() and not self.db.execute('SELECT 1 FROM blocks').fetchone(),'frozen')
        check(not self.db.execute("SELECT 1 FROM commands WHERE status='uncertain'").fetchone(),'unresolved')

    def _get(self,route,**args):
        return self.client.request('GET',route,**args)

    def account(self,permit=None):
        cfg,=self._get('account/config')
        check(cfg.get('acctLv')=='2' and cfg.get('posMode')=='net_mode','account mode unknown')
        row,=self._get('account/balance',ccy='USDT')
        item,=row['details']
        check(item.get('ccy')=='USDT','currency')
        equity=positive(item['eq'])
        check(equity>D('9700'),'mock equity floor')
        positions={}
        for x in self._get('account/positions',instType='SWAP'):
            s=x['instId']
            check(x.get('posSide')=='net' and x.get('mgnMode')=='cross' and s not in positions
                  and s in {v+'-USDT-SWAP' for v in self.spec},'position mode')
            q=D(x['pos'])
            check(q.is_finite() and q,'position quantity')
            positions[s]=q
        pending=self._get('trade/orders-pending',instType='SWAP')
        check(len(pending)==int(permit is not None) and all(x['clOrdId']==permit for x in pending),'pending mismatch')
        return positions

    def order(self,s,cid):
        x,=self._get('trade/order',instId=s,clOrdId=cid)
        check(x.get('instId')==s and x.get('clOrdId')==cid and x.get('ordId'),'wrong order')
        check(x.get('state') in ('live','partially_filled','filled','canceled'),'unknown state')
        n=positive(x['sz'])
        positive(x['px'])
        filled=D(x['accFillSz'])
        check(0<=filled<=n and ((x['state']=='filled' and filled==n)
              or (x['state']=='live' and not filled) or (x['state']=='partially_filled' and 0<filled<n)
              or (x['state']=='canceled' and filled<n)),'fill state')
        if filled:
            positive(x['avgPx'])
        return x

    def _submit(self,route,body,expected):
        cid=body['clOrdId']
        self.enabled()
        with self.db:
            self.db.execute("INSERT INTO commands(route,cid,body,status,request_id) VALUES(?,?,?,'uncertain',?)",
                            (route,cid,dump(body),body.get('reqId','')))
        check(not self.stop.exists(),'manual stop')
        ack,=self.client.request('POST',route,**body)
        x=self.order(body['instId'],cid)
        check(x['ordId']==ack['ordId'] and all(x[k]==v for k,v in expected.items()),'ack or fields')
        if route=='trade/cancel-order':
            check(x['state']=='canceled','cancel unconfirmed')
        elif route=='trade/amend-order':
            check(x['state']=='live','amend unconfirmed')
        else:
            check(x['state']!='canceled','unexpected cancel')
        with self.db:
            self.db.execute("UPDATE commands SET status='confirmed',oid=? WHERE route=? AND cid=?",(x['ordId'],route,cid))
        return x

    def place(self,p):
        try:
            self.enabled()
            validate(p,self.spec)
            cid=p['clOrdId']
            found=self.db.execute("SELECT body,oid FROM commands WHERE route='trade/order' AND cid=?",(cid,)).fetchone()
            if found:
                check(json.loads(found[0])==p and found[1],'conflicting ID')
                check(self.order(p['instId'],cid)['ordId']==found[1],'duplicate drift')
                return found[1]
            pos=self.account()
            prev=pos.get(p['instId'],D(0))
            n=D(p['sz'])*(1 if p['side']=='buy' else -1)
            check((prev*n<0 and abs(n)<=abs(prev)) if p['reduceOnly'] else prev*n>=0,'direction')
            return self._submit('trade/order',p,p)['ordId']
        except Exception as exc:
            self.freeze(exc)
            raise

    def change(self,p,px=None,n=None,*,request_id=None):
        """n means total target contracts. Never amend after any fill."""
        try:
            self.enabled()
            cid=p['clOrdId']
            x=self.order(p['instId'],cid)
            orig=self.db.execute("SELECT body,oid FROM commands WHERE cid=? AND route='trade/order'",(cid,)).fetchone()
            check(orig and orig[1]==x['ordId'],'unknown order')
            expected=json.loads(orig[0])
            check(all(x[k]==expected[k] for k in ('side','tdMode','posSide','reduceOnly','ordType')),'order drift')
            args=dict(instId=p['instId'],clOrdId=cid)
            latest=self.db.execute("SELECT body FROM commands WHERE cid=? AND route='trade/amend-order' ORDER BY seq DESC LIMIT 1",(cid,)).fetchone()
            if latest:
                prior=json.loads(latest[0])
                expected.update(px=prior['newPx'],sz=prior['newSz'])
            check(x['px']==expected['px'] and x['sz']==expected['sz'],'amend drift')
            if px is None and n is None:
                if x['state']=='canceled':
                    check(self.db.execute("SELECT 1 FROM commands WHERE cid=? AND route='trade/cancel-order' AND status='confirmed'",(cid,)).fetchone(),'external cancellation')
                    return x
                self.account(cid)
                return self._submit('trade/cancel-order',args,dict(ordId=x['ordId']))
            check(x['state']=='live' and D(x['accFillSz'])==0 and x['reduceOnly'] is False,'amend blocked')
            self.account(cid)
            expected.update(px=px,sz=n)
            validate(expected,self.spec)
            rid=request_id if request_id is not None else hashlib.sha256(dump([cid,px,n]).encode()).hexdigest()[:32]
            check(re.fullmatch('[A-Za-z0-9]{1,32}',rid),'request id')
            args.update(newPx=px,newSz=n,reqId=rid)
            old=self.db.execute("SELECT body,status FROM commands WHERE route='trade/amend-order' AND cid=? AND request_id=?",(cid,rid)).fetchone()
            if old:
                check(old[1]=='confirmed' and json.loads(old[0])==args and latest and latest[0]==old[0],'stale or conflicting amendment')
                return x
            check(D(n)<=D(x['sz']) and (D(px)<=D(x['px']) if x['side']=='buy' else D(px)>=D(x['px'])),'risk increase')
            check(D(n)<D(x['sz']) or D(px)!=D(x['px']),'unchanged amendment')
            expected['ordId']=x['ordId']
            return self._submit('trade/amend-order',args,expected)
        except Exception as exc:
            self.freeze(exc)
            raise

    def audit(self):
        # Query only. No automatic retry, including on an unknown submission.
        for seq,route,cid,raw,status,oid in self.db.execute('SELECT seq,route,cid,body,status,oid FROM commands ORDER BY seq').fetchall():
            p=json.loads(raw)
            x=self.order(p['instId'],cid)
            check(not oid or oid==x['ordId'],'exchange ID drift')
            if status=='uncertain':
                self.freeze(ValueError())
                if route=='trade/order':
                    check(all(x[k]==v for k,v in p.items()),'lost order mismatch')
                elif route=='trade/cancel-order':
                    check(x['state']=='canceled','lost cancel')
                else:
                    check(x['state']=='live' and D(x['accFillSz'])==0 and
                          x['px']==p['newPx'] and x['sz']==p['newSz'],'lost amend')
                with self.db:
                    self.db.execute("UPDATE commands SET status='observed',oid=? WHERE seq=?",(x['ordId'],seq))
        for cid,raw,oid in self.db.execute("SELECT cid,body,oid FROM commands WHERE route='trade/order'").fetchall():
            p=json.loads(raw)
            x=self.order(p['instId'],cid)
            latest=self.db.execute("SELECT body FROM commands WHERE route='trade/amend-order' AND cid=? ORDER BY seq DESC LIMIT 1",(cid,)).fetchone()
            if latest:
                change=json.loads(latest[0])
                p.update(px=change['newPx'],sz=change['newSz'])
            check(x['ordId']==oid and all(x[k]==v for k,v in p.items()),'latest order mismatch')
            if self.db.execute("SELECT 1 FROM commands WHERE route='trade/cancel-order' AND cid=?",(cid,)).fetchone():
                check(x['state']=='canceled','cancellation mismatch')

class Session(app.App):
    def __init__(self,folder,spec):
        super().__init__(folder,spec)
        self.http=FakeHTTP(self.v)
        self.api=Orders(Signed(self.http),self.db,spec,self.stop)

    def reconcile(self):
        try:
            self.api.audit()
            result=super().reconcile()
            check(self.api.account()==self.v.positions(),'position mismatch')
            return result
        except Exception as exc:
            self.api.freeze(exc)
            raise

    def apply(self,t,bar,asof,now):
        try:
            self.api.enabled()
            check(self.api.account()==self.v.positions(),'position mismatch')
            return super().apply(t,bar,asof,now)
        except Exception as exc:
            self.api.freeze(exc)
            raise

def demo():
    with tempfile.TemporaryDirectory() as folder:
        it=app.offline()
        t,b,spec=next(it)
        a=Session(folder,spec)
        try:
            a.reconcile()
            a.apply(t,b,t+app.H,t+app.H)
            a.close()
            a=Session(folder,spec)
            a.reconcile()
            check(a.apply(t,b,t+app.H,t+app.H)=='duplicate','duplicate')
            for _ in range(23):
                t,b,_=next(it)
                a.apply(t,b,t+app.H,t+app.H)
            a.reconcile()
            result=a.report()
            check(result['fills']==8 and not a.v.positions() and not result['unresolved'],'demo')
            return result
        finally:
            a.close()

if __name__=='__main__':
    check(sys.argv[1:]==['paper'],'Only paper mode is available')
    print(demo())
