"""OKX v5 request/response mapping. No credentials, network or live switch."""
import json
import http.client
from datetime import datetime,timezone
from urllib.parse import urlencode
from decimal import Decimal as D

def check(ok, reason):
    if not ok:
        raise ValueError(reason)

def blocked(*args, **kwargs):
    raise PermissionError('Live transport disabled')

class PrivateHTTPS:
    """Disabled integration boundary. No credential provider is distributed."""
    def __call__(self,method,path,headers,body):
        blocked()
        return self._send(method,path,headers,body)

    def _send(self,method,path,headers,body):
        blocked()
        timestamp=datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        # A future external signer must supply OK-ACCESS-KEY, -SIGN and -PASSPHRASE.
        auth=blocked((timestamp+method+path+body).encode('utf-8'))
        conn=http.client.HTTPSConnection('www.okx.com',timeout=5)
        try:
            conn.request(method,path,body=body.encode('utf-8'),
                         headers={**headers,**auth,'OK-ACCESS-TIMESTAMP':timestamp})
            response=conn.getresponse()
            return response.status,response.read()
        finally:
            conn.close()

class V5:
    def __init__(self, transport=blocked):
        self.transport=transport

    def request(self,method,route,**params):
        path='/api/v5/'+route
        body=''
        if method=='GET':
            path+='?'+urlencode(params)
        else:
            body=json.dumps(params,separators=(',',':'),allow_nan=False)
        status,raw=self.transport(method,path,{'Content-Type':'application/json'},body)
        check(status==200,'HTTP failure')
        obj=json.loads(raw)
        check(obj.get('code')=='0' and isinstance(obj.get('data'),list),'API failure')
        return obj['data']

    def place(self,payload):
        row,=self.request('POST','trade/order',**payload)
        check(row['sCode']=='0' and row['clOrdId']==payload['clOrdId'] and row['ordId'],'order rejected')
        return row['ordId']

    def order(self,s,cid):
        x,=self.request('GET','trade/order',instId=s,clOrdId=cid)
        check(x['instId']==s and x['clOrdId']==cid,'wrong order')
        return x

    def snapshot(self):
        pending=self.request('GET','trade/orders-pending',instType='SWAP')
        check(not pending,'pending orders')
        rows=self.request('GET','account/positions',instType='SWAP')
        pos={}
        for x in rows:
            check(x['posSide']=='net' and x['mgnMode']=='cross' and x['instId'] not in pos,'position mode')
            q=D(x['pos'])
            check(q.is_finite(),'bad qty')
            if q:
                pos[x['instId']]=q
        balance,=self.request('GET','account/balance',ccy='USDT')
        item,=[x for x in balance['details'] if x['ccy']=='USDT']
        eq=D(item['eq'])
        check(eq.is_finite() and eq>0,'equity')
        return pos,eq
