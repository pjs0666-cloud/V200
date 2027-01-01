"""Local-only execution simulator with durable order and fill history."""
import base64,hashlib,hmac,json,sqlite3
from decimal import Decimal as D
from urllib.parse import parse_qs,urlsplit
from adapter import V5,check

def signature(secret,timestamp,method,path,body):
    message=(timestamp+method.upper()+path+body).encode()
    return base64.b64encode(hmac.digest(secret,message,'sha256')).decode('ascii')

def dump(x):
    return json.dumps(x,separators=(',',':'),allow_nan=False)

class Venue:
    def __init__(self,path,spec):
        self.spec=spec
        self.db=sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS orders(cid TEXT PRIMARY KEY,p TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS fills(id TEXT PRIMARY KEY,cid TEXT,n TEXT,px TEXT);
            CREATE TABLE IF NOT EXISTS positions(s TEXT PRIMARY KEY,n TEXT);
        """)
        self.mode='normal'
        self.at=1
        self.posts=0

    def get(self,cid):
        r=self.db.execute('SELECT p FROM orders WHERE cid=?',(cid,)).fetchone()
        return json.loads(r[0]) if r else None

    def validate(self,p):
        s=p['instId']
        check(s.endswith('-USDT-SWAP') and s.split('-')[0] in self.spec,'symbol')
        ct,lot,mn,tick,mx=map(lambda v:D(str(v)),self.spec[s.split('-')[0]])
        n,px=D(p['sz']),D(p['px'])
        check(n.is_finite() and px.is_finite() and mn<=n<=mx and px>0 and not n%lot and not px%tick,'spec')
        check(p['side'] in ('buy','sell') and p['tdMode']=='cross' and p['posSide']=='net'
              and p['ordType']=='limit' and isinstance(p['reduceOnly'],bool),'mode')
        prev=self.positions().get(s,D(0))
        delta=n if p['side']=='buy' else -n
        check((prev*delta<0 and n<=abs(prev)) if p['reduceOnly'] else prev*delta>=0,'direction')

    def positions(self):
        return {s:D(n) for s,n in self.db.execute('SELECT * FROM positions') if D(n)}

    def fill(self,cid,n,event):
        n=D(n)
        with self.db:
            p=self.get(cid)
            prev=self.db.execute('SELECT cid,n,px FROM fills WHERE id=?',(event,)).fetchone()
            if prev:
                check(prev==(cid,str(n),p['px']),'event conflict')
                return False
            check(p['state'] in ('live','partially_filled'),'terminal')
            total=D(p['accFillSz'])+n
            lot=D(str(self.spec[p['instId'].split('-')[0]][1]))
            check(0<n and total<=D(p['sz']) and n%lot==0,'fill size')
            s=p['instId']
            old=self.positions().get(s,D(0))
            new=old+(n if p['side']=='buy' else -n)
            if p['reduceOnly']:
                check(abs(new)<abs(old) and new*old>=0,'overclose')
            avg=(D(p['avgPx'])*D(p['accFillSz'])+D(p['px'])*n)/total
            p.update(accFillSz=str(total),avgPx=str(avg),state='filled' if total==D(p['sz']) else 'partially_filled')
            self.db.execute('INSERT INTO fills VALUES(?,?,?,?)',(event,cid,str(n),p['px']))
            self.db.execute('INSERT OR REPLACE INTO positions VALUES(?,?)',(s,str(new)))
            self.db.execute('UPDATE orders SET p=? WHERE cid=?',(dump(p),cid))
        return True

    def __call__(self,method,path,headers,body):
        route=urlsplit(path)
        def reply(rows):
            return 200,dump(dict(code='0',data=rows))
        if method=='GET':
            check(route.path=='/api/v5/trade/order','route')
            q=parse_qs(route.query)
            p=self.get(q['clOrdId'][0])
            return reply([p] if p and p['instId']==q['instId'][0] else [])
        check(method=='POST','method')
        req=json.loads(body)
        cid=req['clOrdId']
        if route.path=='/api/v5/trade/order':
            self.posts+=1
            mode=self.mode if self.posts==self.at else 'normal'
            if mode=='before':
                raise TimeoutError('unknown')
            self.validate(req)
            check(not self.get(cid),'duplicate order')
            p=dict(req,ordId='sim'+cid,state='live',accFillSz='0',avgPx='0')
            with self.db:
                self.db.execute('INSERT INTO orders VALUES(?,?)',(cid,dump(p)))
            if mode=='partial':
                lot=D(str(self.spec[p['instId'].split('-')[0]][1]))
                self.fill(cid,lot,cid+'a')
            elif mode!='rest':
                self.fill(cid,p['sz'],cid+'a')
            if mode=='after':
                raise TimeoutError('ack lost')
        else:
            p=self.get(cid)
            check(p and p['instId']==req['instId'] and p['state'] in ('live','partially_filled'),'not open')
            if route.path=='/api/v5/trade/cancel-order':
                p['state']='canceled'
            else:
                check(route.path=='/api/v5/trade/amend-order','route')
                check(not D(p['accFillSz']),'amend after fill blocked')
                p.update(px=req['newPx'],sz=req['newSz'])
                self.validate(p)
            with self.db:
                self.db.execute('UPDATE orders SET p=? WHERE cid=?',(dump(p),cid))
        return reply([dict(sCode='0',clOrdId=cid,ordId=p['ordId'])])

class Paper(V5):
    def __init__(self,venue):
        check(type(venue) is Venue,'mock only')
        super().__init__(venue)

    def change(self,p,px=None,n=None):
        cancel=px is None
        args=dict(instId=p['instId'],clOrdId=p['clOrdId'])
        if not cancel:
            args.update(newPx=px,newSz=n)
        row,=self.request('POST','trade/'+('cancel-order' if cancel else 'amend-order'),**args)
        check(row['sCode']=='0' and row['clOrdId']==p['clOrdId'],'change failed')
        x=self.order(p['instId'],p['clOrdId'])
        check(x['state']=='canceled' if cancel else (x['px']==px and x['sz']==n),'change mismatch')
        return x
