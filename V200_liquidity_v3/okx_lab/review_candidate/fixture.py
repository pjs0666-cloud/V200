"""In-memory exchange and virtual clock only."""
import sys,pathlib,ssl,json,hmac,base64,secrets,hashlib
from urllib.parse import urlsplit,parse_qs
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
import controller as c
from controller import D,H,S,INST,guard
T=1796256000000
class Response:
    def __init__(self,rows,status):
        self.status=status
        self.buf=json.dumps(dict(code='0',data=rows)).encode()
    def getheader(self,key,default):
        return 'application/json'
    def read(self,n):
        return self.buf[:n]

class Connection:
    def __init__(self,venue):
        self.v=venue
    def request(self,method,path,body,headers):
        if not path.startswith('/api/v5/public/'):
            ts=headers['OK-ACCESS-TIMESTAMP']
            data=(ts+method+path).encode()+(body or b'')
            sig=base64.b64encode(hmac.new(self.v.material[1],data,hashlib.sha256).digest()).decode()
            guard(hmac.compare_digest(headers['OK-ACCESS-SIGN'],sig),'signature')
        self.result=self.v.respond(method,path,body)
    def getresponse(self):
        return self.result
    def close(self): pass

class Exchange:
    offline_fixture=True
    def __init__(self):
        self.material=(secrets.token_hex(8),secrets.token_bytes(32),secrets.token_hex(8))
        self.now=T+H+90000
        self.cash=D('10000')
        self.expected='10000'
        self.spec={x['instId']:x for x in json.loads((c.ROOT.parent/'public.json').read_text())['data']['instruments?instType=SWAP'] if x['instId'] in INST.values()}
        self.mode='ok'
        self.positions={}
        self.orders={}
        self.posts=0
        self.calls=0
        self.intervals={s:8*H for s in S}
        self.offset={s:0 for s in S}
        self.patch={}
        self.rates={}
        self.marks={'BTC':50000.,'ETH':2500.,'SOL':100.,'DOGE':.2,'XRP':1.,'ADA':.5}

    def __call__(self,host,port,timeout,context):
        guard(host=='www.okx.com' and port==443 and context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED,'TLS')
        return Connection(self)

    def frame(self):
        bars={}
        for j,s in enumerate(S):
            p=self.marks[s]
            hist=[p*(1+(j-2)*.0005*(i-24)+(.006 if i%2 else 0)) for i in range(25)]
            bars[s]=[hist,p,p,p,p,p,0.,p,p]
        return dict(t=self.now//H*H-H,confirmed=True,asof=self.now,bars=bars)

    def run(self,folder,frame=None):
        return c._run(folder,frame or self.frame(),'1234',lambda:self.material,self,
                      lambda:self.now,self.now+240000,self.expected)
    def calendar(self,s):
        interval=self.intervals[s]
        offset=self.offset[s]
        due=((self.now-offset)//interval+1)*interval+offset
        return dict(dict(instId=INST[s],ts=str(self.now),fundingTime=str(due),nextFundingTime=str(due+interval),
                         settState='settled',fundingRate=self.rates.get(s,'0.0001')),**self.patch.get(s,{}))
    def respond(self,method,path,body):
        self.calls+=1
        route=urlsplit(path).path[8:]
        q=parse_qs(urlsplit(path).query)
        if self.mode=='429':
            return Response([],429)
        if method=='POST':
            guard(route=='trade/order','unsupported POST')
            self.posts+=1
            p=json.loads(body)
            cid=p['clOrdId']
            guard(p['ordType']=='ioc' and cid not in self.orders,'duplicate')
            if self.mode=='post429':
                return Response([],429)
            if self.mode=='before':
                raise TimeoutError()
            s=p['instId'].split('-')[0]
            ct=D(self.spec[INST[s]]['ctVal'])
            qty=D(p['sz'])*(1 if p['side']=='buy' else -1)
            if self.mode=='partial':
                qty/=2
            price=D(p['px'])
            fee=-abs(qty)*ct*price*D('.0005')
            pnl=D(0)
            if p['reduceOnly']:
                prior,avg=self.positions[s]
                guard(prior==-qty,'reduce')
                if self.mode=='exit_unknown':
                    raise TimeoutError()
                pnl=prior*ct*(price-avg)
                del self.positions[s]
            else:
                guard(s not in self.positions,'already open')
                self.positions[s]=(qty,price)
            self.cash+=fee+pnl
            oid=str(self.posts)
            self.orders[cid]=dict(p,ordId=oid,state='canceled' if self.mode=='partial' else 'filled',
                                  accFillSz=str(abs(qty)),avgPx=str(price),fee=str(fee),feeCcy='USDT',pnl=str(pnl))
            if self.mode=='after':
                raise TimeoutError()
            return Response([dict(sCode='0',ordId=oid,clOrdId=cid)],200)
        if route=='account/config':
            rows=[dict(acctLv='2',posMode='net_mode' if self.mode!='mode' else 'long_short_mode',uid='1234',perm='read_only,trade')]
        elif route=='public/instruments':
            rows=list(self.spec.values())
        elif route=='public/funding-rate':
            sym=q['instId'][0].split('-')[0]
            rows=[] if self.mode=='missing' and sym=='SOL' else [self.calendar(sym)]
        elif route=='account/leverage-info':
            rows=[dict(mgnMode='cross',lever='2' if self.mode=='leverage' else '1',instId=q['instId'][0])]
        elif route=='account/bills':
            rows=[{'type':'8'}] if self.mode=='bill' else []
        elif route=='trade/orders-pending':
            rows=[{}] if self.mode=='pending' else []
        elif route=='trade/order':
            item=self.orders.get(q['clOrdId'][0])
            rows=[item] if item else []
        elif route in ('account/positions','account/balance'):
            rows=[]
            total=D(0)
            for s,(n,p) in self.positions.items():
                mark=D(str(self.marks[s]))
                pnl=n*D(self.spec[INST[s]]['ctVal'])*(mark-p)
                total+=pnl
                rows.append(dict(instId=INST[s],posSide='net',mgnMode='cross',lever='1',pos=str(n),
                                 avgPx=str(p),markPx=str(mark),upl=str(pnl)))
            if route=='account/balance':
                eq=self.cash+total
                rows=[dict(details=[dict(ccy='USDT',frozenBal='0',eq=str(eq),cashBal=str(self.cash),availEq=str(eq))])]
        else:
            raise ValueError('unrecognized route')
        return Response(rows,200)
