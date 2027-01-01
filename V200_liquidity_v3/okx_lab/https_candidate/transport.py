"""One-shot HTTPS, no credential discovery, retries, redirects, proxies or live CLI."""
import base64,hashlib,hmac,http.client,json,re,ssl
from datetime import datetime,timezone
from urllib.parse import urlencode

HOST='www.okx.com'
READ={'account/config':(), 'account/balance':('ccy',), 'account/positions':('instType',),
      'trade/orders-pending':('instType',),'trade/order':('instId','clOrdId')}
WRITE={'trade/order','trade/cancel-order','trade/amend-order'}

class Denied(RuntimeError): pass
class Uncertain(RuntimeError): pass
class RateLimited(RuntimeError): pass

def guard(condition,reason):
    if not condition:
        raise Denied(reason)

def headers(material,ts,method,path,body):
    key,secret,phrase=material
    guard(isinstance(secret,bytes) and secret and all(isinstance(x,str) and x.isascii()
          and x.isprintable() and x for x in (key,phrase)),'missing material')
    signed=(ts+method+path).encode('ascii')+body
    tag=base64.b64encode(hmac.digest(secret,signed,'sha256')).decode('ascii')
    return {'OK-ACCESS-KEY':key,'OK-ACCESS-PASSPHRASE':phrase,'OK-ACCESS-TIMESTAMP':ts,
            'OK-ACCESS-SIGN':tag,'Content-Type':'application/json','Accept':'application/json'}

def prepare(method,route,args):
    path='/api/v5/'+route
    if method=='GET':
        guard(route in READ and set(args)==set(READ[route]),'GET route or parameters')
        if route=='account/balance':
            guard(args['ccy']=='USDT','currency')
        if 'instType' in args:
            guard(args['instType']=='SWAP','market')
        if route=='trade/order':
            guard(re.fullmatch(r'[A-Z0-9]+-USDT-SWAP',args['instId']) and
                  re.fullmatch('[A-Za-z0-9]{1,32}',args['clOrdId']),'order identity')
        return path+('?' + urlencode([(k,args[k]) for k in READ[route]]) if args else ''),b''
    guard(method=='POST' and route in WRITE,'unsupported route')
    return path,json.dumps(args,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')

def verified_context():
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_default_certs(ssl.Purpose.SERVER_AUTH)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    guard(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,'TLS verification required')
    return ctx

def once(conn,method,path,body,auth):
    try:
        conn.request(method,path,body=body if method=='POST' else None,headers=auth)
        res=conn.getresponse()
        if res.status==429:
            raise RateLimited('HTTP 429; stop')
        guard(res.status==200,'HTTP error or redirect')
        guard(res.getheader('Content-Type','').split(';')[0].strip().lower()=='application/json','content type')
        data=res.read(1048577)
        guard(len(data)<=1048576,'response size')
        obj=json.loads(data.decode('utf-8'))
        guard(type(obj) is dict,'response schema')
        if obj.get('code')=='50011':
            raise RateLimited('API throttle; stop')
        guard(obj.get('code')=='0' and type(obj.get('data')) is list and
              all(type(x) is dict for x in obj['data']),'API rejection or invalid data')
        return obj['data']
    finally:
        auth.clear()
        conn.close()

class Transport:
    def __init__(self):
        self._provider=None
        self._injected=None
        self._permission=None
        self.halted=False
        self._checked=False

    @classmethod
    def manual_read_only(cls,provider,*,confirmation):
        # No provider is included for an actual account. Never called by the paper runner.
        guard(confirmation=='EXPLICIT_READ_ONLY' and callable(provider),'manual decision required')
        obj=cls()
        obj._provider=provider
        return obj

    def request(self,method,route,**args):
        guard(not self.halted,'transport halted')
        guard(self._provider is not None,'default offline')
        if self._injected is None:
            guard(method=='GET','remote writes disabled')
            guard(route=='account/config' or self._checked,'account inspection required')
        if method=='POST':
            guard(self._permission is not None,'no execution policy')
            self._permission(route,args)
        path,body=prepare(method,route,args)
        conn=None
        auth={}
        try:
            ctx=verified_context()
            factory=self._injected if self._injected is not None else http.client.HTTPSConnection
            conn=factory(HOST,port=443,timeout=5,context=ctx)
            ts=datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
            auth=headers(self._provider(),ts,method,path,body)
            rows=once(conn,method,path,body,auth)
            if self._injected is None and route=='account/config':
                guard(len(rows)==1 and rows[0].get('acctLv')=='2' and rows[0].get('posMode')=='net_mode'
                      and rows[0].get('perm')=='read_only','unverified account or permissions')
                self._checked=True
            if method=='POST':
                guard(len(rows)==1 and rows[0].get('sCode')=='0','individual order rejection')
                ack=rows[0]
                guard(ack.get('clOrdId')==args['clOrdId'] and isinstance(ack.get('ordId'),str)
                      and ack['ordId'],'order correlation')
                if route=='trade/amend-order':
                    guard(ack.get('reqId')==args['reqId'],'amend correlation')
            return rows
        except RateLimited:
            self.halted=True
            raise
        except Denied:
            self.halted=True
            raise
        except Exception:
            self.halted=True
            raise Uncertain('request not confirmed; no resend') from None
        finally:
            auth.clear()
