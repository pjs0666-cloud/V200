import sys,pathlib,tempfile,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from runner import Session,app
class Sequence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec=next(app.offline())[2]
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.open()
        self.a.v.mode='rest'
        self.p=dict(instId='BTC-USDT-SWAP',tdMode='cross',posSide='net',ordType='limit',sz='1',px='50000',side='buy',clOrdId='seq',reduceOnly=False)
        self.api.place(self.p)
        self.api.change(self.p,'49999','0.9')
    def open(self):
        self.a=Session(self.tmp.name,self.spec)
        self.addCleanup(self.a.close)
        self.api=self.a.api
    def test_two(self):
        self.assertEqual(self.api.change(self.p,'49998','0.8')['sz'],'0.8')
        self.api.change(self.p,'49998','0.8')
        self.assertEqual(self.api.change(self.p)['state'],'canceled')
        self.assertEqual(self.api.change(self.p)['state'],'canceled')
        self.assertEqual(sum(method=='POST' for method,path in self.a.http.calls),4)
        self.assertEqual(self.a.db.execute("SELECT count(distinct request_id) FROM commands WHERE route='trade/amend-order'").fetchone()[0],2)
        self.a.close()
        self.open()
        self.api.audit()
        self.assertEqual(self.a.v.get('seq')['state'],'canceled')
    def test_repeated_id(self):
        self.api.change(self.p,'49998','0.8',request_id='r2')
        self.api.change(self.p,'49998','0.8',request_id='r2')
        self.assertRaises(ValueError,self.api.change,self.p,'49997','0.7',request_id='r2')
        self.assertEqual(sum(m=='POST' for m,p in self.a.http.calls),3)
    def test_old_id(self):
        self.api.change(self.p,'49998','0.8')
        self.assertRaises(ValueError,self.api.change,self.p,'49999','0.9')
        self.assertEqual(self.a.v.get('seq')['sz'],'0.8')
    def test_lost_second(self):
        self.a.http.failure='after'
        self.assertRaises(TimeoutError,self.api.change,self.p,'49998','0.8',request_id='r2')
        self.a.close()
        self.open()
        self.api.audit()
        self.assertEqual(self.a.db.execute("SELECT status FROM commands WHERE request_id='r2'").fetchone()[0],'observed')
        self.assertRaises(ValueError,self.api.change,self.p,'49998','0.8',request_id='r2')
        self.assertFalse(any(m=='POST' for m,p in self.a.http.calls))
    def test_before_second(self):
        self.a.http.failure='before'
        self.assertRaises(TimeoutError,self.api.change,self.p,'49998','0.8')
        self.a.close()
        self.open()
        self.assertRaises(ValueError,self.api.audit)
        self.assertEqual(self.a.v.get('seq')['sz'],'0.9')
        self.assertFalse(any(m=='POST' for m,p in self.a.http.calls))
    def test_lost_cancel(self):
        self.api.change(self.p,'49998','0.8')
        self.a.http.failure='after'
        self.assertRaises(TimeoutError,self.api.change,self.p)
        self.a.close()
        self.open()
        self.api.audit()
        self.assertEqual(self.a.v.get('seq')['state'],'canceled')
        self.assertFalse(any(m=='POST' for m,p in self.a.http.calls))
    def test_ack_is_not_confirmation(self):
        self.a.http.failure='ack_only'
        self.assertRaises(ValueError,self.api.change,self.p,'49998','0.8')
        self.assertEqual(self.a.v.get('seq')['sz'],'0.9')
        self.a.close()
        self.open()
        self.assertRaises(ValueError,self.api.audit)
        self.assertTrue(self.a.stop.exists())
        self.assertFalse(any(m=='POST' for m,p in self.a.http.calls))
    def test_wrong_reqid(self):
        self.a.http.failure='wrong_req'
        self.assertRaisesRegex(ValueError,'request id mismatch',self.api.change,self.p,'49998','0.8')
        self.assertTrue(self.a.stop.exists())
    def test_partial_total_block(self):
        self.a.v.fill('seq','0.4','partial')
        before=len([m for m,p in self.a.http.calls if m=='POST'])
        self.assertRaises(ValueError,self.api.change,self.p,'49998','0.4')
        self.assertEqual(before,len([m for m,p in self.a.http.calls if m=='POST']))
        self.assertEqual(self.a.v.get('seq')['sz'],'0.9')
    def test_racing_fill(self):
        self.a.http.failure='race'
        self.assertRaises(ValueError,self.api.change,self.p,'49998','0.8')
        self.assertEqual(self.a.v.get('seq')['state'],'filled')
        self.a.close()
        self.open()
        self.assertRaises(ValueError,self.api.audit)
        self.assertTrue(self.a.stop.exists())
        self.assertFalse(any(m=='POST' for m,p in self.a.http.calls))
if __name__=='__main__':
    unittest.main()
