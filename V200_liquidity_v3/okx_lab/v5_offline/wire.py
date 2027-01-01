"""No socket, URL opener, credential file, or live transport."""
import base64,hashlib,hmac,json,re,secrets
from datetime import datetime,timezone
from decimal import Decimal as D
from urllib.parse import urlencode,urlsplit
from venue import Venue,signature,dump,check

GET={'account/config','account/balance','account/positions','trade/order','trade/orders-pending'}
POST={'trade/order','trade/cancel-order','trade/amend-order'}

def encode(method,route,args):
    check((method=='GET' and route in GET) or (method=='POST' and route in POST),'disabled route')
    path='/api/v5/'+route
    if method=='GET':
        return path+('?' + urlencode(args) if args else ''),''
    return path,dump(args)

def stamp(now):
    check(now.tzinfo is not None,'UTC required')
    return now.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')

class FakeHTTP:
    def __init__(self,venue):
        check(type(venue) is Venue,'mock venue only')
        self.v=venue
        self.config={'acctLv':'2','posMode':'net_mode'}
        self.equity='10000'
        self.position_mode='net'
        self.failure=''
        self.calls=[]
        self._token=secrets.token_hex(12)
        self._phrase=secrets.token_hex(12)
        self._secret=secrets.token_bytes(32)

    def receive(self,method,path,h,body):
        ts=h['OK-ACCESS-TIMESTAMP']
        check(re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z',ts),'timestamp')
        dt=datetime.fromisoformat(ts)
        check(abs((datetime.now(timezone.utc)-dt).total_seconds())<30,'clock skew')
        expected=hmac.new(self._secret,(ts+method+path+body).encode(),hashlib.sha256).digest()
        check(hmac.compare_digest(expected,base64.b64decode(h['OK-ACCESS-SIGN'],validate=True))
              and h['OK-ACCESS-KEY']==self._token and h['OK-ACCESS-PASSPHRASE']==self._phrase
              and h['Content-Type']=='application/json','authentication')
        route=urlsplit(path).path
        self.calls.append((method,route))
        def reply(data):
            return 200,dump({'code':'0','data':data})
        if self.failure=='429':
            return 429,''
        if self.failure=='api':
            return 200,dump(dict(code='50011',data=[]))
        if self.failure=='bad':
            return 200,'{}'
        if method=='GET':
            check(not body,'GET body')
            if path=='/api/v5/account/config':
                return reply([self.config])
            if path=='/api/v5/account/balance?ccy=USDT':
                return reply([dict(details=[dict(ccy='USDT',eq=self.equity)])])
            if path=='/api/v5/account/positions?instType=SWAP':
                return reply([dict(instId=s,posSide=self.position_mode,mgnMode='cross',pos=str(n))
                              for s,n in self.v.positions().items()])
            if path=='/api/v5/trade/orders-pending?instType=SWAP':
                return reply([json.loads(p) for p, in self.v.db.execute('SELECT p FROM orders')
                              if json.loads(p)['state'] in ('live','partially_filled')])
        if method=='POST' and self.failure=='item':
            return reply([dict(sCode='51000',sMsg='rejected')])
        if method=='POST' and self.failure=='before':
            raise TimeoutError()
        if route=='/api/v5/trade/amend-order' and self.failure in ('ack_only','race'):
            req=json.loads(body)
            cid=req['clOrdId']
            p=self.v.get(cid)
            if self.failure=='race':
                # Concurrent fill before the change. The smaller total is already filled.
                self.v.fill(cid,req['newSz'],cid+'race')
                p=self.v.get(cid)
                p.update(state='filled',sz=req['newSz'],px=req['newPx'])
                with self.v.db:
                    self.v.db.execute('UPDATE orders SET p=? WHERE cid=?',(dump(p),cid))
            return reply([dict(sCode='0',clOrdId=cid,ordId=p['ordId'],reqId=req['reqId'])])
        result=self.v(method,path,{},body)
        if route=='/api/v5/trade/amend-order':
            data=json.loads(result[1])
            data['data'][0]['reqId']='wrong' if self.failure=='wrong_req' else json.loads(body)['reqId']
            result=200,dump(data)
        if method=='POST' and self.failure=='after':
            raise TimeoutError()
        if method=='POST' and self.failure=='wrong':
            return reply([dict(sCode='0',clOrdId='other',ordId='1')])
        return result

class Signed:
    def __init__(self,fake):
        check(type(fake) is FakeHTTP,'non-mock disabled')
        self.http=fake

    def request(self,method,route,**args):
        path,body=encode(method,route,args)
        f=self.http
        check(type(f) is FakeHTTP,'mock only')
        ts=stamp(datetime.now(timezone.utc))
        headers={'OK-ACCESS-KEY':f._token,'OK-ACCESS-PASSPHRASE':f._phrase,
                 'OK-ACCESS-SIGN':signature(f._secret,ts,method,path,body),
                 'OK-ACCESS-TIMESTAMP':ts,'Content-Type':'application/json'}
        try:
            status,raw=f.receive(method,path,headers,body)
        except TimeoutError:
            raise TimeoutError('unknown result') from None
        except Exception:
            raise ValueError('transport rejected') from None
        finally:
            headers.clear()
        check(status==200,'HTTP 429' if status==429 else 'HTTP failure')
        try:
            obj=json.loads(raw)
        except Exception:
            raise ValueError('invalid response') from None
        check(isinstance(obj,dict) and obj.get('code')=='0' and isinstance(obj.get('data'),list),'API failure')
        rows=obj['data']
        check(all(isinstance(x,dict) for x in rows),'schema')
        if method=='POST':
            check(len(rows)==1 and rows[0].get('sCode')=='0','individual rejection')
            check(rows[0].get('clOrdId')==args['clOrdId'] and isinstance(rows[0].get('ordId'),str)
                  and rows[0]['ordId'],'ack mismatch')
            if route=='trade/amend-order':
                check(rows[0].get('reqId')==args['reqId'],'request id mismatch')
        return rows
