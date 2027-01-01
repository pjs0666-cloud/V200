import sys,pathlib,tempfile,unittest
from datetime import datetime
from unittest.mock import patch
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from runner import *
from wire import signature,encode,stamp

class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t,cls.b,cls.spec=next(app.offline())
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.open()
        self.p=dict(instId='BTC-USDT-SWAP',tdMode='cross',posSide='net',ordType='limit',sz='1',
                    px='50000',side='buy',clOrdId='case01',reduceOnly=False)
    def open(self):
        self.a=Session(self.tmp.name,self.spec)
        self.addCleanup(self.a.close)
        self.api=self.a.api
    def enter(self):
        return self.a.apply(self.t,self.b,self.t+app.H,self.t+app.H)
    def test_vectors(self):
        ts=stamp(datetime.fromisoformat('2001-02-03T13:05:06.789123+09:00'))
        self.assertEqual(ts,'2001-02-03T04:05:06.789Z')
        for method,params,target in [('POST',dict(instId='BTC-USDT-SWAP',sz='0.01'),'AY4oASg78aibetS/fikODonC7db6gCmwYDbqIRjS0DI='),
        ('GET',dict(instId='BTC-USDT-SWAP',clOrdId='case01'),'96HoQ83qSp9KH3xKtED9KegOGmxambY8sKjipzSlQcQ=')]:
            path,body=encode(method,'trade/order',params)
            self.assertEqual(signature(bytes(range(32)),ts,method,path,body),target)
    def test_tamper(self):
        with patch('wire.signature',return_value='AAAA'):
            self.assertRaises(ValueError,self.enter)
        self.assertTrue(self.a.stop.exists())
    def test_skew(self):
        with patch('wire.stamp',return_value='2000-01-01T00:00:00.000Z'):
            self.assertRaises(ValueError,self.enter)
    def test_route(self):
        self.assertRaises(ValueError,Signed,object())
        self.assertRaises(ValueError,encode,'POST','account/set-leverage',{})
        self.assertRaises(ValueError,encode,'GET','trade/order?abc',{})
    def test_config(self):
        for cfg in [{},{'acctLv':'2','posMode':'long_short_mode'},{'acctLv':'4','posMode':'net_mode'}]:
            self.a.http.config=cfg
            self.assertRaises(ValueError,self.api.account)
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_equity(self):
        self.a.http.equity='9700'
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_position(self):
        self.enter()
        self.a.http.position_mode='short'
        self.assertRaises(ValueError,self.a.reconcile)
        self.assertTrue(self.a.stop.exists())
    def test_429(self):
        self.a.http.failure='429'
        self.assertRaisesRegex(ValueError,'429',self.enter)
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(len(self.a.http.calls),1)
    def test_api(self):
        self.a.http.failure='api'
        self.assertRaisesRegex(ValueError,'API failure',self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_schema(self):
        self.a.http.failure='bad'
        self.assertRaises(ValueError,self.enter)
    def test_item(self):
        self.a.http.failure='item'
        self.assertRaisesRegex(ValueError,'individual',self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_wrong_ack(self):
        self.a.http.failure='wrong'
        self.assertRaisesRegex(ValueError,'ack mismatch',self.enter)
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,1)
    def test_precision(self):
        for field,value in [('px','50000.01'),('sz','1.001'),('sz','0'),('sz','1e1'),('sz',1.0),
                            ('sz','NaN'),('sz','1000000000000000'),('clOrdId','x'*33),('posSide','long')]:
            self.assertRaises(ValueError,validate,dict(self.p,**{field:value}),self.spec)
        validate(dict(self.p,sz='0.01',px='50000.1'),self.spec)
    def test_duplicate(self):
        oid=self.api.place(self.p)
        self.assertEqual(oid,self.api.place(self.p))
        self.assertRaises(ValueError,self.api.place,dict(self.p,sz='2'))
        self.assertEqual(self.a.v.posts,1)
    def test_change(self):
        self.a.v.mode='rest'
        self.api.place(self.p)
        self.assertEqual(self.api.change(self.p,'49999.9','0.50')['sz'],'0.50')
        self.assertEqual(self.api.change(self.p)['state'],'canceled')
        self.assertEqual([x[1] for x in self.a.http.calls if x[0]=='POST'],
            ['/api/v5/trade/order','/api/v5/trade/amend-order','/api/v5/trade/cancel-order'])
    def test_amend_limit(self):
        self.a.v.mode='rest'
        self.api.place(self.p)
        self.assertRaises(ValueError,self.api.change,self.p,'50001','2')
    def test_partial(self):
        self.a.v.mode='partial'
        self.assertRaises(ValueError,self.enter)
        self.assertTrue(self.a.stop.exists())
        cid=self.a.v.db.execute('SELECT cid FROM orders').fetchone()[0]
        order=self.a.v.get(cid)
        self.assertTrue(0<D(order['accFillSz'])<D(order['sz']))
        self.assertEqual(order['state'],'canceled')
        self.a.close()
        self.open()
        self.assertRaises(ValueError,self.a.reconcile)
        self.assertEqual(self.a.v.posts,0)
    def test_unknown_before(self):
        self.a.http.failure='before'
        self.assertRaises(TimeoutError,self.enter)
        self.a.close()
        self.open()
        self.assertRaises(ValueError,self.a.reconcile)
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_unknown_after(self):
        self.a.v.mode='after'
        self.a.v.at=4
        self.assertRaises(TimeoutError,self.enter)
        self.a.close()
        self.open()
        self.assertEqual(self.a.reconcile()['fills'],4)
        self.assertRaises(ValueError,self.enter)
        self.assertEqual(self.a.v.posts,0)
    def test_cancel_timeout(self):
        self.a.v.mode='rest'
        self.api.place(self.p)
        self.a.http.failure='after'
        self.assertRaises(TimeoutError,self.api.change,self.p)
        self.a.close()
        self.open()
        self.api.audit()
        self.assertEqual(self.a.v.get('case01')['state'],'canceled')
        self.assertRaises(ValueError,self.api.change,self.p)
        self.assertEqual(self.a.v.posts,0)
    def test_amend_timeout(self):
        self.a.v.mode='rest'
        self.api.place(self.p)
        self.a.http.failure='after'
        self.assertRaises(TimeoutError,self.api.change,self.p,'49999','0.5')
        self.a.close()
        self.open()
        self.api.audit()
        self.assertEqual(self.a.v.get('case01')['sz'],'0.5')
        self.assertRaises(ValueError,self.api.change,self.p,'49999','0.5')
    def test_stale(self):
        self.assertRaises(ValueError,self.a.apply,self.t,self.b,self.t+app.H,self.t+app.H+60001)
        self.assertEqual(self.a.v.posts,0)
    def test_redaction(self):
        self.enter()
        data=' '.join(self.a.db.iterdump())+' '.join(self.a.v.db.iterdump())+str(self.a.http.calls)
        self.assertTrue(not any(x in data for x in [self.a.http._token,self.a.http._phrase,self.a.http._secret.hex(),'OK-ACCESS']))
    def test_full_day(self):
        self.assertAlmostEqual(demo()['net'],-367.27644218132446)
if __name__=='__main__':
    unittest.main()
