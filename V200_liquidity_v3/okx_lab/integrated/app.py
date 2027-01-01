import sys,pathlib,sqlite3,json,time,hashlib,csv,copy,math
from decimal import Decimal as D
from datetime import datetime,timezone
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.extend(map(str,(ROOT,ROOT.parent,ROOT.parent/'execution')))
import engine as e
from venue import Venue,Paper,dump,check
H=e.H
def stamp(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).date().isoformat()

def offline():
    raw=json.loads((ROOT.parent/'public.json').read_text())['data']
    spec=e.contracts(raw['instruments?instType=SWAP'])
    start=1796126400000
    end=1798675200000
    source={}
    for s in e.S:
        inst=s+'-USDT-SWAP'
        rates={int(x['fundingTime']):float(x['realizedRate']) for x in raw['funding-rate-history?instId='+inst+'&limit=400']}
        with (ROOT.parent.parent/'market_data'/(inst+'_5m.csv')).open(encoding='utf-8-sig') as f:
            a={}
            for x in csv.DictReader(f):
                t=int(x['ts'])
                check(x['confirm']=='1' and t not in a,'unconfirmed/duplicate')
                a[t]=tuple(float(x[k]) for k in ('open','high','low','close'))
        hourly={}
        for t in range(start,end,H):
            w=[a[t+i*300000] for i in range(12)]
            hourly[t]=(w[0][0],max(r[1] for r in w),min(r[2] for r in w),w[-1][3])
        source[s]=hourly,rates
    for t in range(1796256000000,end,H):
        bar={}
        for s,(a,r) in source.items():
            o,h,l,c=a[t]
            bar[s]=[[a[t-i*H][3] for i in range(25,0,-1)],c,l,h,c,o,r[t] if t%(8*H)==0 else 0.]
        yield t,bar,spec

def build(t,logs,spec,state):
    orders=[]
    gross=0.
    for s,q,p,action in logs:
        ct,lot,mn,tick,mx=map(lambda v:D(str(v)),spec[s])
        n=round(abs(D(str(q)))/ct/lot)*lot
        px=round(D(str(p))/tick)*tick
        check(abs(float(n*ct)-abs(q))<1e-7 and mn<=n<=mx,'contract')
        if action=='entry':
            value=abs(q*p)
            check(value<=state['base']*.350001,'single exposure')
            gross+=value
        cid=hashlib.sha256(f'paper1-{t}-{s}-{action}'.encode()).hexdigest()[:32]
        orders.append(dict(instId=s+'-USDT-SWAP',tdMode='cross',posSide='net',ordType='limit',
                     sz=format(n,'f'),px=format(px,'f'),side='buy' if q>0 else 'sell',
                     clOrdId=cid,reduceOnly=action!='entry'))
    check(len(orders)<=4 and gross<=state['base']*1.250001,'exposure')
    return orders

class App:
    def __init__(self,folder,spec):
        self.root=pathlib.Path(folder)
        self.root.mkdir(exist_ok=True)
        self.stop=self.root/'STOP'
        self.lock=sqlite3.connect(self.root/'lock.sqlite',timeout=0)
        self.lock.execute('BEGIN EXCLUSIVE')
        self.db=sqlite3.connect(self.root/'ledger.sqlite')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS meta(id INTEGER PRIMARY KEY, spec TEXT);
        CREATE TABLE IF NOT EXISTS bars(t INTEGER PRIMARY KEY,state TEXT,orders TEXT,done INTEGER);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,cid TEXT,t INTEGER,s TEXT,qty TEXT,px TEXT,fee TEXT);
        CREATE TABLE IF NOT EXISTS faults(reason TEXT);
        """)
        self.spec=spec
        snapshot=json.dumps(spec,sort_keys=True,allow_nan=False)
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO meta VALUES(1,?)',(snapshot,))
        self.saved=self.db.execute('SELECT spec FROM meta').fetchone()[0]
        self.v=Venue(self.root/'exchange.sqlite',spec)
        self.api=Paper(self.v)

    def close(self):
        self.v.db.close()
        self.db.close()
        self.lock.close()

    def state(self):
        row=self.db.execute('SELECT state FROM bars WHERE done=1 ORDER BY t DESC LIMIT 1').fetchone()
        return json.loads(row[0]) if row else e.initial()

    def fault(self,x):
        self.stop.touch()
        with self.db:
            self.db.execute('INSERT INTO faults VALUES(?)',(type(x).__name__+' '+str(x)[:100],))

    def compare(self,a):
        check(json.dumps(self.spec,sort_keys=True,allow_nan=False)==self.saved,'contract drift')
        expected={s+'-USDT-SWAP':round(q/self.spec[s][0],10) for s,(q,p) in a['pos'].items()}
        actual=self.v.positions()
        check(expected.keys()==actual.keys() and all(abs(float(actual[k])-v)<1e-8 for k,v in expected.items()),'position mismatch')
        n=self.v.db.execute('SELECT count(*) FROM fills').fetchone()[0]
        check(n==self.db.execute('SELECT count(*) FROM events').fetchone()[0],'fill count mismatch')

    def finish(self,t,a,orders):
        before=self.state()
        cash=before['cash']-(a['fund']-before['fund'])
        with self.db:
            for p in orders:
                cid=p['clOrdId']
                x=self.api.order(p['instId'],cid)
                if x['state'] in ('live','partially_filled'):
                    self.api.change(x)
                    raise ValueError('remainder canceled, frozen for review')
                check(x['state']=='filled' and all(x[k]==v for k,v in p.items()) and D(x['accFillSz'])==D(p['sz']),'order mismatch')
                s=p['instId'].split('-')[0]
                rows=self.v.db.execute('SELECT id,n,px FROM fills WHERE cid=?',(cid,)).fetchall()
                check(sum(D(n) for _,n,_ in rows)==D(p['sz']),'quantity mismatch')
                for event,n,px in rows:
                    check(D(px)==D(p['px']),'execution mismatch')
                    qty=D(n)*D(str(self.spec[s][0]))*(1 if p['side']=='buy' else -1)
                    fee=abs(qty)*D(px)*D('.0005')
                    cash-=float(fee)
                    if p['reduceOnly']:
                        cash-=float(qty)*(float(px)-before['pos'][s][1])
                    self.db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',(event,cid,t,s,str(qty),px,str(fee)))
            check(abs(cash-a['cash'])<1e-6,'cash mismatch')
            self.compare(a)
            self.db.execute('UPDATE bars SET done=1 WHERE t=?',(t,))

    def reconcile(self):
        try:
            for t,a,p in self.db.execute('SELECT t,state,orders FROM bars WHERE done=0').fetchall():
                self.finish(t,json.loads(a),json.loads(p))
            self.compare(self.state())
            check(not any(json.loads(x[0])['state']!='filled' for x in self.v.db.execute('SELECT p FROM orders')),'open or canceled order')
            known={x[0] for x in self.db.execute('SELECT DISTINCT cid FROM events')}
            check(known=={x[0] for x in self.v.db.execute('SELECT cid FROM orders')},'order history mismatch')
            previous=None
            for t,raw,record in self.db.execute('SELECT t,orders,state FROM bars WHERE done=1 ORDER BY t'):
                check((previous is None or t==previous+H) and json.loads(record)['last']==t,'ledger gap')
                previous=t
                for p in json.loads(raw):
                    cid=p['clOrdId']
                    x=self.api.order(p['instId'],cid)
                    check(all(x[k]==v for k,v in p.items()) and D(x['accFillSz'])==D(p['sz'])
                          and D(x['avgPx'])==D(p['px']),'history drift')
                    total=D(0)
                    for event,n,px in self.v.db.execute('SELECT id,n,px FROM fills WHERE cid=?',(cid,)):
                        s=p['instId'].split('-')[0]
                        qty=D(n)*D(str(self.spec[s][0]))*(1 if p['side']=='buy' else -1)
                        row=self.db.execute('SELECT cid,t,s,qty,px,fee FROM events WHERE id=?',(event,)).fetchone()
                        check(row and row[:3]==(cid,t,s) and D(row[3])==qty and D(row[4])==D(px)==D(p['px'])
                              and D(row[5])==abs(qty)*D(px)*D('.0005'),'fill drift')
                        total+=D(n)
                    check(total==D(p['sz']),'history size')
            a=self.state()
            n,fees=self.db.execute('SELECT COUNT(*),COALESCE(SUM(CAST(fee AS REAL)),0) FROM events').fetchone()
            check(n==a['fills'] and abs(fees-a['fees'])<1e-6,'fee mismatch')
            running={}
            cash=10000.-a['fund']-fees
            for s,q,p in self.db.execute('SELECT s,qty,px FROM events ORDER BY rowid'):
                if s in running:
                    prev,entry=running.pop(s)
                    check(abs(prev+float(q))<1e-7,'bad close')
                    cash+=prev*(float(p)-entry)
                else:
                    running[s]=(float(q),float(p))
            check(abs(cash-a['cash'])<1e-6 and running.keys()==a['pos'].keys() and
                  all(abs(q-a['pos'][s][0])<1e-7 and abs(p-a['pos'][s][1])<1e-7 for s,(q,p) in running.items()),'balance mismatch')
            return self.state()
        except Exception as x:
            self.fault(x)
            raise

    def apply(self,t,bar,asof,now):
        try:
            a=self.state()
            check(not self.stop.exists() and not self.db.execute('SELECT 1 FROM faults').fetchone(),'latched')
            check(not self.db.execute('SELECT 1 FROM bars WHERE done=0').fetchone(),'reconcile first')
            self.compare(a)
            if a['last']==t:
                return 'duplicate'
            check(t%H==0 and 0<=now-asof<60000 and 0<=now-t-H<300000,'stale or unconfirmed')
            logs=e.step(a,t,bar,self.spec)
            orders=build(t,logs,self.spec,a)
            with self.db:
                self.db.execute('INSERT INTO bars VALUES(?,?,?,0)',(t,dump(a),dump(orders)))
            for p in orders:
                check(not self.stop.exists(),'manual stop')
                self.api.place(p)
                x=self.api.order(p['instId'],p['clOrdId'])
                if x['state']!='filled':
                    self.api.change(x)
                    raise ValueError('incomplete: canceled remainder')
            self.finish(t,a,orders)
            return 'halt' if a['stop'] else 'committed'
        except Exception as x:
            self.fault(x)
            raise

    def report(self):
        a=self.state()
        days={}
        for t,raw in self.db.execute('SELECT t,state FROM bars WHERE done=1 ORDER BY t'):
            x=json.loads(raw)
            days[stamp(t)]=[stamp(t),x['equity'],x['equity']/x['base']-1,int(x['equity']>=1.05*x['base']),x['dd'],x['fills'],x['stop']]
        for name,head,rows in [('days','utc equity ret hit mdd cumulative_fills stopped',days.values()),
                               ('fills','event cid bar_ms symbol base_qty price fee',self.db.execute('SELECT * FROM events ORDER BY rowid'))]:
            with (self.root/(name+'.csv')).open('w',newline='') as f:
                w=csv.writer(f)
                w.writerow(head.split())
                w.writerows(rows)
        with (self.root/'venue_fills.csv').open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow(['event','cid','contracts','price','booked'])
            for event,cid,n,px in self.v.db.execute('SELECT * FROM fills ORDER BY rowid'):
                w.writerow([event,cid,n,px,bool(self.db.execute('SELECT 1 FROM events WHERE id=?',(event,)).fetchone())])
        result=dict(net=a.get('equity',10000)-10000,mdd=a['dd'],fees=a['fees'],funding=a['fund'],
                    bars=self.db.execute('SELECT COUNT(*) FROM bars WHERE done=1').fetchone()[0],
                    hits=sum(x[3] for x in days.values()),days=len(days),fills=a['fills'],risk_stop=a['stop'],
                    frozen=self.stop.exists(),unresolved=self.db.execute('SELECT count(*) FROM bars WHERE done=0').fetchone()[0])
        (self.root/'report.json').write_text(dump(result))
        return result

def replay(folder):
    app=None
    try:
        for t,b,spec in offline():
            if app is None:
                app=App(folder,spec)
                last=app.reconcile()['last']
            if last is not None and t<=last:
                continue
            if app.state()['stop'] or app.apply(t,b,t+H,t+H)=='halt':
                break
        return app.report()
    except Exception:
        if app:
            app.report()
        raise
    finally:
        if app:
            app.close()

def watch():
    import forward
    folder=ROOT/'public_paper'
    if (folder/'STOP').exists():
        raise RuntimeError('manual stop')
    app=None
    try:
        if (folder/'ledger.sqlite').exists():
            with sqlite3.connect(folder/'ledger.sqlite') as reader:
                spec=json.loads(reader.execute('SELECT spec FROM meta').fetchone()[0])
            reader.close()
            app=App(folder,{k:tuple(v) for k,v in spec.items()})
            app.reconcile()
            check(not app.db.execute('SELECT 1 FROM faults').fetchone(),'latched')
        while True:
            a=app.state() if app else e.initial()
            if app and (app.stop.exists() or a['stop']):
                break
            requested=int(time.time()*1000)
            if requested%H<61000:
                time.sleep((62000-requested%H)/1000)
                continue
            t,b,m=forward.snapshot(a)
            if b:
                if app is None:
                    app=App(folder,m)
                    old=app.reconcile()
                    if old['last'] is not None:
                        continue
                check(m==app.spec,'spec change')
                now=int(time.time()*1000)
                app.apply(t,b,requested,now)
                print(app.report(),flush=True)
            time.sleep(60)
    except Exception as x:
        if app:
            app.fault(x)
            app.report()
        else:
            folder.mkdir(exist_ok=True)
            (folder/'STOP').touch()
        raise
    finally:
        if app:
            app.close()

if __name__=='__main__':
    if sys.argv[1:]==['replay']:
        print(replay(ROOT/'replay'))
    elif sys.argv[1:]==['public-paper']:
        watch()
    else:
        raise SystemExit('replay | public-paper')
