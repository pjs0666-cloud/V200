import json
from decimal import Decimal as D
from urllib.parse import urlsplit,parse_qs

class MockHTTP:
    def __init__(self):
        self.pos={}
        self.eq=D('10000')
        self.orders={}
        self.posts=0
        self.mode='ok'
        self.calls=[]
        self.pending=[]
    def __call__(self,method,path,headers,body):
        self.calls.append((method,path,body))
        u=urlsplit(path)
        q=parse_qs(u.query)
        def reply(data):
            return 200,json.dumps(dict(code='0',data=data))
        if method=='POST' and u.path=='/api/v5/trade/order':
            self.posts+=1
            p=json.loads(body)
            s=p['instId']
            cid=p['clOrdId']
            if self.mode=='timeout_before':
                raise TimeoutError()
            if self.mode=='http':
                return 503,''
            if self.mode=='api':
                return 200,'{"code":"50011","data":[]}'
            if self.mode=='bad':
                return 200,'{'
            if self.mode=='reject' or cid in self.orders:
                return reply([dict(sCode='51000')])
            qty=D(p['sz'])
            if self.mode=='partial':
                qty/=2
            self.pos[s]=self.pos.get(s,D(0))+qty*(1 if p['side']=='buy' else -1)
            self.eq-=D('0.1')
            oid=str(self.posts)
            self.orders[cid]=dict(p,ordId=oid,accFillSz=str(qty),avgPx=p['px'],
                                  state='partially_filled' if self.mode=='partial' else 'filled')
            if self.mode=='timeout_after':
                raise TimeoutError()
            return reply([dict(sCode='0',clOrdId=cid,ordId=oid)])
        if method!='GET':
            raise ValueError('method')
        if u.path=='/api/v5/trade/order':
            return reply([self.orders[q['clOrdId'][0]]])
        if u.path=='/api/v5/trade/orders-pending':
            return reply(self.pending)
        if u.path=='/api/v5/account/positions':
            return reply([dict(instId=s,pos=str(v),posSide='net',mgnMode='cross') for s,v in self.pos.items()])
        if u.path=='/api/v5/account/balance':
            return reply([dict(details=[dict(ccy='USDT',eq=str(self.eq))])])
        raise ValueError('route')
