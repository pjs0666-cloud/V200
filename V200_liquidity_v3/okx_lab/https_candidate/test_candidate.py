import pathlib,sys,tempfile,unittest,ssl
from unittest.mock import patch
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
import paper,transport
from paper import Candidate,runner,Denied,RateLimited,FakeConnection
from transport import Transport,Uncertain
class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t,cls.b,cls.spec=next(runner.app.offline())
    def setUp(self):
        no_net=patch('http.client.HTTPSConnection',side_effect=AssertionError('no network'))
        self.dial=no_net.start()
        self.addCleanup(no_net.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.open()
    def tearDown(self):
        self.dial.assert_not_called()
    def open(self):
        self.a=Candidate(self.tmp.name,self.spec)
        self.addCleanup(self.a.close)
    def start(self):
        self.a.reconcile()
    def enter(self):
        return self.a.apply(self.t,self.b,self.t+3600000,self.t+3600000)
    def restart(self):
        self.a.close()
        self.open()
    def test_off(self):
        self.assertRaises(Denied,Transport().request,'GET','account/config')
        self.assertRaises(Denied,Transport().request,'POST','trade/order')
        self.assertRaises(Denied,Transport.manual_read_only,lambda:None,confirmation='no')
        self.assertRaises(Denied,self.enter)
    def test_tls(self):
        ctx=transport.verified_context()
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode,ssl.CERT_REQUIRED)
        self.assertGreaterEqual(ctx.minimum_version,ssl.TLSVersion.TLSv1_2)
    def test_paths(self):
        self.assertEqual(transport.prepare('GET','trade/order',dict(clOrdId='test',instId='ETH-USDT-SWAP')),
                         ('/api/v5/trade/order?instId=ETH-USDT-SWAP&clOrdId=test',b''))
        self.assertRaises(Denied,transport.prepare,'POST','account/set-leverage',{})
        self.assertRaises(Denied,transport.prepare,'GET','trade/order',dict(instId='BTC-USDT-SWAP',clOrdId='1&x'))
        self.assertRaises(Denied,self.a.api.client.request,'POST','trade/order')
    def test_no_plan(self):
        self.start()
        p=dict(instId='BTC-USDT-SWAP',clOrdId='direct',ordType='limit',posSide='net',
               tdMode='cross',side='buy',px='50000',sz='1',reduceOnly=False)
        self.assertRaises(Denied,self.a.api.place,p)
        self.assertEqual(self.a.v.posts,0)
    def test_unknown_mode(self):
        self.a.http.config['posMode']='long_short_mode'
        self.assertRaises(ValueError,self.start)
        self.assertTrue(self.a.stop.exists())
    def test_429(self):
        self.a.http.failure='429'
        self.assertRaises(RateLimited,self.start)
        self.assertEqual(len(self.a.http.calls),1)
        self.restart()
        self.assertRaises(Denied,self.start)
        self.assertFalse(self.a.http.calls)
    def test_redirect(self):
        with patch.object(FakeConnection,'getresponse',return_value=paper.Reply(307,'')):
            self.assertRaises(Denied,self.start)
        self.assertEqual(len(self.a.http.calls),1)
    def test_post_429(self):
        self.start()
        original=self.a.http.receive
        def throttle(method,path,h,body):
            if method=='POST':
                self.a.http.failure='429'
            return original(method,path,h,body)
        with patch.object(self.a.http,'receive',side_effect=throttle):
            self.assertRaises(RateLimited,self.enter)
        self.assertEqual(sum(m=='POST' for m,p in self.a.http.calls),1)
        self.assertEqual(self.a.v.posts,0)
        self.restart()
        self.assertRaises(Denied,self.start)
        self.assertFalse(self.a.http.calls)
    def test_bad_amend_ack(self):
        self.start()
        self.a.v.mode='rest'
        real=self.a.api.change
        def alter(x):
            self.a.http.failure='wrong_req'
            return real(x,x['px'],'0.5',request_id='r1')
        with patch.object(self.a.api,'change',side_effect=alter):
            self.assertRaisesRegex(Denied,'amend correlation',self.enter)
        self.assertTrue(self.a.stop.exists())
    def test_no_secrets_in_journal(self):
        self.start()
        self.enter()
        text=' '.join(self.a.db.iterdump())+' '.join(self.a.v.db.iterdump())+str(self.a.http.calls)
        self.assertFalse(any(v in text for v in ('OK-ACCESS-',self.a.http._token,self.a.http._phrase,self.a.http._secret.hex())))
    def test_item(self):
        self.start()
        self.a.http.failure='item'
        self.assertRaises(Denied,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_partial(self):
        self.start()
        self.a.v.mode='partial'
        self.assertRaises(ValueError,self.enter)
        self.assertEqual([p for m,p in self.a.http.calls if m=='POST'],
                         ['/api/v5/trade/order','/api/v5/trade/cancel-order'])
        self.assertEqual(self.a.report()['unresolved'],1)
    def test_timeout_before(self):
        self.start()
        self.a.http.failure='before'
        self.assertRaises(Uncertain,self.enter)
        self.assertEqual(sum(m=='POST' for m,p in self.a.http.calls),1)
        self.restart()
        self.assertRaises(ValueError,self.start)
        self.assertFalse(any(m=='POST' for m,p in self.a.http.calls))
    def test_timeout_after(self):
        self.start()
        self.a.v.mode='after'
        self.a.v.at=4
        self.assertRaises(Uncertain,self.enter)
        self.restart()
        self.start()
        self.assertEqual(self.a.state()['fills'],4)
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_stale(self):
        self.start()
        self.assertRaises(ValueError,self.a.apply,self.t,self.b,self.t+3600000,self.t+3660001)
        self.assertEqual(self.a.v.posts,0)
    def test_stop(self):
        self.start()
        self.a.stop.touch()
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_amend_cancel(self):
        self.start()
        self.a.v.mode='rest'
        change=self.a.api.change
        def before_cancel(x):
            from decimal import Decimal as D
            qty=D(x['sz'])
            lot=D(str(self.spec[x['instId'].split('-')[0]][1]))
            for i in (1,2):
                updated=change(x,x['px'],str(qty-lot*i),request_id='r'+str(i))
                self.assertEqual(D(updated['sz']),qty-lot*i)
            return change(x)
        with patch.object(self.a.api,'change',side_effect=before_cancel):
            self.assertRaisesRegex(ValueError,'incomplete',self.enter)
        self.assertEqual([p.split('/')[-1] for m,p in self.a.http.calls if m=='POST'],
                         ['order','amend-order','amend-order','cancel-order'])
    def test_sign(self):
        for method,args,expected in [('GET',{'instId':'BTC-USDT-SWAP','clOrdId':'case01'},'96HoQ83qSp9KH3xKtED9KegOGmxambY8sKjipzSlQcQ='),
             ('POST',{'instId':'BTC-USDT-SWAP','sz':'0.01'},'AY4oASg78aibetS/fikODonC7db6gCmwYDbqIRjS0DI=')]:
            path,body=transport.prepare(method,'trade/order',args)
            h=transport.headers(('unit',bytes(range(32)),'unit'),'2001-02-03T04:05:06.789Z',method,path,body)
            self.assertEqual(h['OK-ACCESS-SIGN'],expected)
    def test_day(self):
        self.assertAlmostEqual(paper.demo()['net'],-367.27644218132446)
if __name__=='__main__':
    unittest.main()
