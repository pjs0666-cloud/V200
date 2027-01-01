"""Opt-in source candidate. No CLI for live use and no credential provider."""
import sys,pathlib,time,json,sqlite3,hashlib,copy,http.client,re
from datetime import datetime,timezone
from decimal import Decimal as D
from urllib.parse import urlencode
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.extend([str(ROOT),str(ROOT.parent/'integrated'),str(ROOT.parent/'https_candidate')])
import app
import transport as tls
from transport import guard,Denied,RateLimited
H=app.H
S=app.e.S
INST={s:s+'-USDT-SWAP' for s in S}
WINDOW=H+600000

def fresh(now,t):
    guard(type(t) is int and 0<=now-t<=30000,'stale observation')

def schedule(now,rows,previous,held):
    guard(set(rows)==set(S),'schedule coverage')
    out={}
    for s in S:
        r=rows[s]
        guard(r['instId']==INST[s],'schedule identity')
        guard(r.get('settState')=='settled','settlement incomplete or unknown')
        # fundingRate is a forecast. Never apply it to equity or cash.
        values=[r.get(k) for k in ('ts','fundingTime','nextFundingTime')]
        guard(all(isinstance(v,str) and re.fullmatch('[0-9]{13}',v) for v in values),'invalid schedule time')
        ts,a,b=map(int,values)
        fresh(now,ts)
        interval=b-a
        guard(now<a<b and a-now<=interval and interval<=24*H,'missing or delayed settlement time')
        if previous:
            before,following,seen=previous[s]
            guard(ts>=seen and interval==following-before,'schedule interval changed')
            if now<before:
                guard((a,b)==(before,following),'schedule shifted')
            else:
                guard(s not in held and ts>=before and a==following and now<following,'unverified rollover')
        out[s]=[a,b,ts]
    return out

def money(x):
    guard(type(x) is str and re.fullmatch(r'-?[0-9]{1,18}(?:\.[0-9]{1,18})?',x),'decimal')
    return D(x)

def exact(x,y):
    return abs(x-y)<=D('0.00000001')

def payload(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)

def run_reviewed_cycle(folder,frame,*,activate=False,review=None,provider=None):
    """Future operator entry. No network unless explicitly authorized in operator code."""
    guard(activate is True and callable(provider) and type(review) is dict,'disabled')
    guard(review.get('choice')=='MANUAL_REMOTE_WRITE_REVIEWED' and review.get('host')==tls.HOST
          and review.get('folder')==str(pathlib.Path(folder).resolve()) and
          re.fullmatch('[0-9]{1,32}',review.get('uid','')) and
          0<review.get('expires_ms',0)-int(time.time()*1000)<=300000,'manual review required')
    return _run(folder,frame,review['uid'],provider,http.client.HTTPSConnection,
                lambda:int(time.time()*1000),review['expires_ms'],review['initial_usdt'],review)

def _run(folder,frame,uid,material,factory,clock,expires,initial_usdt,review=None):
    # Test and production both traverse the same transaction and HTTP assembly.
    remote=review is not None
    if remote:
        guard(factory is http.client.HTTPSConnection and review.get('choice')=='MANUAL_REMOTE_WRITE_REVIEWED'
              and review.get('uid')==uid and review.get('host')==tls.HOST
              and review.get('folder')==str(pathlib.Path(folder).resolve()) and
              0<expires-int(time.time()*1000)<=300000,'manual approval')
    else:
        guard(factory is not http.client.HTTPSConnection and getattr(factory,'offline_fixture',False) is True,'offline only')
    guard(money(initial_usdt)>0,'explicit opening equity required')
    folder=pathlib.Path(folder)
    folder.mkdir(exist_ok=True)
    stop=folder/'STOP'
    throttle=folder/'RATE_LIMIT'
    lock=sqlite3.connect(folder/'writer.sqlite',timeout=0)
    db=sqlite3.connect(folder/'account.sqlite',timeout=0)
    try:
        lock.execute('BEGIN EXCLUSIVE')
        db.executescript("""
        CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, state TEXT);
        CREATE TABLE IF NOT EXISTS plans(t INTEGER PRIMARY KEY, body TEXT, done INTEGER);
        CREATE TABLE IF NOT EXISTS intents(cid TEXT PRIMARY KEY,t INTEGER,p TEXT,status TEXT,oid TEXT);
        CREATE TABLE IF NOT EXISTS faults(reason TEXT);
        CREATE TABLE IF NOT EXISTS fills(cid TEXT PRIMARY KEY,avg TEXT,n TEXT,fee TEXT,pnl TEXT);
        """)
        guard(not throttle.exists() and not db.execute("SELECT 1 FROM faults WHERE reason='RateLimited'").fetchone(),'rate limit latch')
        fp=hashlib.sha256((str(remote)+uid).encode()).hexdigest()
        row=db.execute('SELECT state FROM account').fetchone()
        state=json.loads(row[0]) if row else dict(owner=fp,opening=initial_usdt,base=initial_usdt,cash=initial_usdt,peak=initial_usdt,last=None,
                                                pos={},calendar={},spec=None,fees='0',dd=0)
        guard(state['owner']==fp and D(state['opening'])==D(initial_usdt),'wrong ledger')
        if not row:
            guard(not any(db.execute('SELECT 1 FROM '+table).fetchone() for table in ('plans','intents','fills')),'lost account state')
        ctx=tls.verified_context()
        write_ticket=None
        def request(route,**args):
            nonlocal write_ticket
            now=clock()
            guard(now<expires,'approval expired')
            method='POST' if route in ('trade/order',) and 'side' in args else 'GET'
            if method=='POST':
                guard(write_ticket==(route,payload(args)) and not stop.exists() and not db.in_transaction,'no durable plan')
                write_ticket=None
            if route in ('account/bills','account/leverage-info','public/funding-rate','public/instruments'):
                path='/api/v5/'+route+'?'+urlencode(args)
                body=b''
            else:
                path,body=tls.prepare(method,route,args)
            ts=datetime.fromtimestamp(now/1000,timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
            auth={} if route.startswith('public/') else tls.headers(material(),ts,method,path,body)
            conn=factory(tls.HOST,port=443,timeout=5,context=ctx)
            try:
                if method=='POST':
                    guard(not stop.exists() and clock()<expires,'stopped')
                    fresh(clock(),frame['asof'])
                    for a,_,seen in state['calendar'].values():
                        fresh(clock(),seen)
                        guard(a>clock()+60000,'settlement too close')
                rows=tls.once(conn,method,path,body,auth)
            finally:
                auth.clear()
            if method=='POST':
                guard(len(rows)==1 and rows[0].get('sCode')=='0' and rows[0].get('clOrdId')==args['clOrdId']
                      and rows[0].get('ordId'),'ack rejected')
            return rows

        def config():
            c,=request('account/config')
            guard(c.get('acctLv')=='2' and c.get('posMode')=='net_mode' and c.get('uid')==uid
                  and set(c.get('perm','').split(','))=={'read_only','trade'},'account mismatch')
        def calendar():
            rows={}
            for s in S:
                received=request('public/funding-rate',instId=INST[s])
                guard(len(received)==1,'missing or duplicate schedule')
                rows[s]=received[0]
            return schedule(clock(),rows,state['calendar'],state['pos'])
        def snapshot():
            config()
            guard(not request('trade/orders-pending',instType='SWAP'),'pending orders')
            guard(not request('account/bills',instType='SWAP',type='8'),'funding ledger unsupported')
            positions={}
            upl=D(0)
            gross=D(0)
            for p in request('account/positions',instType='SWAP'):
                s=p['instId'].split('-')[0]
                guard(s in S and p['instId']==INST[s] and p['posSide']=='net' and p['mgnMode']=='cross'
                      and money(p['lever'])==1 and s not in positions,'position mode')
                n=money(p['pos'])
                guard(n and s in state['pos'],'unexpected position')
                price=money(p['avgPx'])
                mark=money(p['markPx'])
                ct=money(state['spec'][s][0])
                expected=(mark-price)*ct*n
                guard(mark>0 and exact(money(p['upl']),expected),'unrealized mismatch')
                upl+=expected
                gross+=abs(n)*ct*mark
                positions[s]=[str(n),str(price)]
            guard(positions.keys()==state['pos'].keys() and all(
                list(map(D,positions[s]))==list(map(D,state['pos'][s])) for s in positions),'position mismatch')
            balance,=request('account/balance',ccy='USDT')
            item,=balance['details']
            guard(item['ccy']=='USDT' and money(item['frozenBal'])==0,'balance mode')
            equity=money(item['eq'])
            guard(money(item['cashBal'])==D(state['cash']) and exact(equity,D(state['cash'])+upl)
                  and equity>0,'balance mismatch')
            return equity,gross,money(item['availEq'])

        def persist():
            db.execute('INSERT OR REPLACE INTO account VALUES(1,?)',(payload(state),))
        def lookup(p):
            rows=request('trade/order',instId=p['instId'],clOrdId=p['clOrdId'])
            guard(len(rows)==1,'order not uniquely confirmed')
            x=rows[0]
            guard(all(x[k]==p[k] for k in ('instId','clOrdId','side','posSide','tdMode','ordType'))
                  and x['reduceOnly'] is p['reduceOnly'] and money(x['sz'])==money(p['sz'])
                  and money(x['px'])==money(p['px']) and x['ordId'],'order mismatch')
            return x
        def settle(p,oid=None):
            cid=p['clOrdId']
            x=lookup(p)
            guard(not oid or x['ordId']==oid,'wrong order')
            guard(x['state']=='filled' and money(x['accFillSz'])==money(p['sz']),'unsettled order')
            px=money(x['avgPx'])
            fee=money(x['fee'])
            guard(px>0 and (px<=D(p['px']) if p['side']=='buy' else px>=D(p['px']))
                  and x['feeCcy']=='USDT' and fee<=0,'execution price or fee')
            s=p['instId'].split('-')[0]
            n=D(p['sz'])*(1 if p['side']=='buy' else -1)
            ct=D(state['spec'][s][0])
            pnl=D(0)
            if p['reduceOnly']:
                old,entry=map(D,state['pos'][s])
                guard(n==-old,'reduce only')
                pnl=old*ct*(px-entry)
                del state['pos'][s]
            else:
                guard(s not in state['pos'],'duplicate exposure')
                state['pos'][s]=[str(n),str(px)]
            guard(exact(pnl,money(x['pnl'])),'realized mismatch')
            state['cash']=str(D(state['cash'])+fee+pnl)
            state['fees']=str(D(state['fees'])-fee)
            with db:
                db.execute('INSERT INTO fills VALUES(?,?,?,?,?)',(cid,str(px),str(n),str(fee),str(pnl)))
                db.execute("UPDATE intents SET status='confirmed',oid=? WHERE cid=?",(x['ordId'],cid))
                persist()

        if stop.exists() and not db.execute("SELECT 1 FROM intents WHERE status='uncertain'").fetchone():
            raise Denied('manual stop')
        config()
        unfinished=db.execute("SELECT p FROM intents WHERE status='uncertain'").fetchall()
        if unfinished:
            stop.touch()
            for raw, in unfinished:
                settle(json.loads(raw))
            snapshot()
            raise Denied('reconciled; operator review required')
        guard(not db.execute('SELECT 1 FROM faults').fetchone() and not db.execute('SELECT 1 FROM plans WHERE done=0').fetchone(),'review required')
        guard(not stop.exists(),'stopped')
        for raw,oid in db.execute("SELECT p,oid FROM intents WHERE status='confirmed' ORDER BY rowid DESC LIMIT 8"):
            x=lookup(json.loads(raw))
            guard(x['ordId']==oid and x['state']=='filled' and money(x['accFillSz'])==money(x['sz']),'order drift')
            stored=db.execute('SELECT avg,fee,pnl FROM fills WHERE cid=?',(x['clOrdId'],)).fetchone()
            guard(stored and list(map(D,stored))==[money(x[k]) for k in ('avgPx','fee','pnl')],'fill drift')
        t=frame['t']
        now=clock()
        fresh(now,frame['asof'])
        guard(t%H==0 and 0<=now-t-H<300000 and frame['confirmed'] is True,'stale or open bar')
        guard(state['last'] is None or t in (state['last'],state['last']+H),'bar gap')
        raw=request('public/instruments',instType='SWAP')
        spec=app.e.contracts(raw)
        meta={r['instId']:r for r in raw}
        specs={}
        for s in S:
            item=meta[INST[s]]
            guard(money(item['ctMult'])==1,'contract multiplier')
            specs[s]=[str(item[k]) for k in ('ctVal','lotSz','minSz','tickSz','maxMktSz','maxLmtSz','maxLmtAmt')]
            guard(all(money(y)>0 for y in specs[s]),'contract bounds')
        guard(state['spec'] is None or state['spec']==specs,'contract drift')
        state['spec']=specs
        state['calendar']=calendar()
        equity,gross,free=snapshot()
        if not row:
            guard(not state['pos'] and not gross and equity==D(initial_usdt)==free,'opening balance')
            with db:
                persist()
        if state['last']==t:
            return 'duplicate'
        if t//H%24==0:
            guard(not state['pos'],'overnight')
            state['base']=str(equity)
        guard(equity>D(state['base'])*D('.97') and equity>D(state['peak'])*D('.88') and gross<=equity*D('1.45'),'loss/exposure stop')
        bars=frame['bars']
        for s in S:
            r=bars[s]
            guard(len(r)==9 and r[6]==0 and 0<r[7]<=r[8]<=r[7]*1.003 and r[7]*.995<=r[1]<=r[8]*1.005,'bad quote or unsupported funding')
        model=app.e.initial()
        model.update(cash=float(state['cash']),base=float(state['base']),peak=float(state['peak']),last=state['last'],
                     pos={s:[float(D(n)*D(specs[s][0])),float(px)] for s,(n,px) in state['pos'].items()})
        logs=app.e.step(model,t,bars,spec)
        near=any(a-clock()<=WINDOW for a,b,seen in state['calendar'].values())
        if near and state['pos'] and not logs:
            logs=[[s,-float(D(n)*D(specs[s][0])),app.e.price(bars[s][7 if D(n)>0 else 8],-float(n),spec[s][3]),'funding-exit']
                  for s,(n,px) in state['pos'].items()]
        if near and not state['pos']:
            logs=[]
        orders=app.build(t,logs,spec,model)
        budget=D(0)
        for p in orders:
            s=p['instId'].split('-')[0]
            p['ordType']='ioc'
            p['clOrdId']=hashlib.sha256((fp+p['clOrdId']).encode()).hexdigest()[:32]
            ct,lot,mn,tick,mx,lmt,amt=map(D,specs[s])
            n,px=money(p['sz']),money(p['px'])
            value=n*px*ct
            guard(mn<=n<=min(mx,lmt) and n%lot==0 and px>0 and px%tick==0 and value<=amt,'precision')
            guard(abs(float(px)/bars[s][1]-1)<=.005,'price collar')
            if not p['reduceOnly']:
                budget+=value
                guard(value<=equity*D('.35') and s not in state['pos'],'position cap')
            else:
                guard(D(state['pos'][s][0])==n*(1 if p['side']=='sell' else -1),'reduce direction')
        guard(budget<=min(equity*D('1.25'),free*D('.99')) or budget==0,'insufficient unlevered balance')
        with db:
            persist()
            db.execute('INSERT INTO plans VALUES(?,?,0)',(t,payload(orders)))
        for p in orders:
            s=p['instId'].split('-')[0]
            lev,=request('account/leverage-info',instId=p['instId'],mgnMode='cross')
            guard(lev['instId']==p['instId'] and lev['mgnMode']=='cross' and money(lev['lever'])==1,'unsupported leverage')
            state['calendar']=calendar()
            equity,gross,free=snapshot()
            if not p['reduceOnly']:
                guard(all(a-clock()>WINDOW for a,_,_ in state['calendar'].values()),'boundary')
                guard(len(state['pos'])<4 and equity>D(state['base'])*D('.97') and equity>D(state['peak'])*D('.88'),'risk')
                value=D(p['sz'])*D(p['px'])*D(specs[s][0])
                guard(value<=min(free*D('.99'),equity*D('.35')) and gross+value<=equity*D('1.25'),'risk budget')
            with db:
                persist()
                db.execute("INSERT INTO intents VALUES(?,?,?,'uncertain','')",(p['clOrdId'],t,payload(p)))
            write_ticket=('trade/order',payload(p))
            ack,=request('trade/order',**p)
            settle(p,ack['ordId'])
            equity,gross,free=snapshot()
        state.update(last=t,peak=str(max(equity,D(state['peak']))),dd=max(state['dd'],float(1-equity/max(equity,D(state['peak'])))))
        with db:
            persist()
            db.execute('UPDATE plans SET done=1 WHERE t=?',(t,))
        guard(not model['stop'] and equity>D(state['peak'])*D('.88') and equity>D(state['base'])*D('.97'),'risk halt')
        return dict(t=t,orders=len(orders),positions=len(state['pos']),cash=state['cash'],fees=state['fees'])
    except Exception as err:
        db.rollback()
        stop.touch()
        if isinstance(err,RateLimited):
            throttle.touch()
        with db:
            db.execute('INSERT INTO faults VALUES(?)',(type(err).__name__,))
        raise
    finally:
        db.close()
        lock.close()
