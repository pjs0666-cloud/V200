import sys,pathlib,tempfile,time,json,ssl
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.extend([str(ROOT),str(ROOT.parent/'v5_offline')])
import runner
from wire import FakeHTTP
from transport import Transport,guard,Denied,RateLimited,HOST

class Reply:
    def __init__(self,status,raw):
        self.status=status
        self.raw=raw.encode()
    def getheader(self,name,default):
        return 'application/json; charset=utf-8'
    def read(self,size):
        return self.raw[:size]

class FakeConnection:
    def __init__(self,backend,host,*,port,timeout,context):
        guard(type(backend) is FakeHTTP and host==HOST and port==443 and timeout==5,'endpoint')
        guard(context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED,'tls')
        self.backend=backend
        self.closed=False
    def request(self,method,path,body,headers):
        guard((method=='GET' and body is None) or (method=='POST' and type(body) is bytes),'wire bytes')
        self.reply=Reply(*self.backend.receive(method,path,headers,(body or b'').decode('utf8')))
    def getresponse(self):
        return self.reply
    def close(self):
        self.closed=True

class PaperTransport(Transport):
    def __init__(self,backend,db,stop):
        super().__init__()
        guard(type(backend) is FakeHTTP,'test only')
        self._provider=lambda:(backend._token,backend._secret,backend._phrase)
        self._injected=lambda *a,**kw:FakeConnection(backend,*a,**kw)
        self.db,self.stop=db,stop
        self._permission=self.authorize
        self.limited=stop.parent/'RATE_LIMIT'
        self.deadline=0
    def request(self,method,route,**args):
        guard(not self.limited.exists(),'rate limit latch')
        try:
            return super().request(method,route,**args)
        except RateLimited:
            self.limited.touch()
            self.stop.touch()
            raise
    def authorize(self,route,args):
        guard(time.monotonic()<self.deadline,'expired plan')
        guard(not self.stop.exists(),'manual stop')
        guard(not self.db.execute('SELECT 1 FROM blocks').fetchone(),'risk latch')
        row=self.db.execute("SELECT route,cid,body FROM commands WHERE status='uncertain'").fetchall()
        guard(len(row)==1 and row[0][0]==route and row[0][1]==args.get('clOrdId')
              and json.loads(row[0][2])==args and not self.db.in_transaction,'uncommitted command')
        pending=self.db.execute('SELECT orders FROM bars WHERE done=0').fetchall()
        guard(len(pending)==1,'no risk-approved bar')
        plan=[x for x in json.loads(pending[0][0]) if x['clOrdId']==args.get('clOrdId')]
        guard(len(plan)==1 and plan[0]['instId']==args.get('instId'),'unknown risk intent')
        if route=='trade/order':
            guard(plan[0]==args,'risk plan mismatch')

class Candidate(runner.Session):
    def __init__(self,folder,spec):
        # Retain existing Orders checks, App plan transactions and full reconciliation.
        super().__init__(folder,spec)
        self.api.client=PaperTransport(self.http,self.db,self.stop)
        self.ready=False
    def reconcile(self):
        self.ready=False
        result=super().reconcile()
        self.ready=True
        return result
    def apply(self,t,bar,asof,now):
        guard(self.ready,'restart reconciliation required')
        self.api.client.deadline=time.monotonic()+min(60000-(now-asof),300000-(now-t-runner.app.H))/1000
        try:
            return super().apply(t,bar,asof,now)
        finally:
            self.api.client.deadline=0

def demo():
    with tempfile.TemporaryDirectory() as folder:
        it=runner.app.offline()
        t,b,m=next(it)
        a=Candidate(folder,m)
        try:
            a.reconcile()
            a.apply(t,b,t+runner.app.H,t+runner.app.H)
            a.close()
            a=Candidate(folder,m)
            a.reconcile()
            guard(a.apply(t,b,t+runner.app.H,t+runner.app.H)=='duplicate','duplicate')
            for i in range(23):
                t,b,m=next(it)
                a.apply(t,b,t+runner.app.H,t+runner.app.H)
            a.reconcile()
            report=a.report()
            guard(not a.v.positions() and report['fills']==8 and not report['unresolved'],'unsettled')
            return report
        finally:
            a.close()

if __name__=='__main__':
    guard(sys.argv[1:] in ([],['paper']),'paper only')
    print(demo())
