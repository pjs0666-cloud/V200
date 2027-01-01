import sys,pathlib,unittest,tempfile,copy
from unittest.mock import patch
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
import app
from app import App,D,H
from venue import signature
import forward

class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stream=app.offline()
        cls.bars=[next(stream) for _ in range(25)]
        cls.spec=cls.bars[0][2]

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.new()
    def new(self):
        self.a=App(self.tmp.name,self.spec)
        self.addCleanup(self.a.close)
    def do(self,i=0):
        t,b,_=self.bars[i]
        return self.a.apply(t,b,t+H,t+H)

    def test_day(self):
        self.do()
        self.assertEqual(len(self.a.v.positions()),4)
        self.assertEqual(sum(n>0 for n in self.a.v.positions().values()),2)
        self.a.close()
        self.new()
        self.a.reconcile()
        self.assertEqual(self.do(),'duplicate')
        self.assertEqual(self.a.v.posts,0)
        for i in range(1,24):
            self.do(i)
        self.assertFalse(self.a.v.positions())
        report=self.a.report()
        self.assertEqual(report['fills'],8)
        self.assertAlmostEqual(report['net'],-367.276442181324,6)
        self.assertTrue(report['fees']>0)
        self.a.reconcile()

    def test_gap(self):
        self.do()
        self.assertRaises(ValueError,self.do,2)
        self.assertTrue(self.a.stop.exists())

    def test_stale(self):
        t,b,_=self.bars[0]
        self.assertRaises(ValueError,self.a.apply,t,b,t+H,t+H+60000)
        self.assertEqual(self.a.v.posts,0)

    def test_timeout_last(self):
        self.a.v.mode='after'
        self.a.v.at=4
        self.assertRaises(TimeoutError,self.do)
        self.a.close()
        self.new()
        self.assertEqual(self.a.reconcile()['fills'],4)
        self.assertRaisesRegex(ValueError,'latched',self.do,1)
        self.assertEqual(self.a.v.posts,0)

    def test_timeout_first(self):
        self.a.v.mode='after'
        self.assertRaises(TimeoutError,self.do)
        self.a.close()
        self.new()
        self.assertRaises(ValueError,self.a.reconcile)
        self.assertEqual(self.a.v.posts,0)
        self.assertEqual(self.a.report()['unresolved'],1)

    def test_before(self):
        self.a.v.mode='before'
        self.assertRaises(TimeoutError,self.do)
        self.assertRaises(ValueError,self.a.reconcile)
        self.assertFalse(self.a.v.positions())
        self.assertEqual(self.a.v.posts,1)

    def test_partial_cancel(self):
        self.a.v.mode='partial'
        self.assertRaisesRegex(ValueError,'remainder',self.do)
        cid=self.a.v.db.execute('SELECT cid FROM orders').fetchone()[0]
        x=self.a.v.get(cid)
        self.assertEqual(x['state'],'canceled')
        self.assertTrue(0<D(x['accFillSz'])<D(x['sz']))
        self.assertEqual(self.a.report()['unresolved'],1)
        self.assertRaises(ValueError,self.a.reconcile)

    def test_amend_and_cancel(self):
        self.a.v.mode='rest'
        p=dict(instId='BTC-USDT-SWAP',tdMode='cross',posSide='net',side='buy',ordType='limit',
               sz='1',px='50000',clOrdId='test1',reduceOnly=False)
        self.a.api.place(p)
        self.assertRaises(ValueError,self.a.api.change,p,'50000.01','1')
        self.assertEqual(self.a.api.change(p,'50001','2')['sz'],'2')
        self.assertEqual(self.a.api.change(p)['state'],'canceled')
        self.assertRaises(ValueError,self.a.api.change,p,'50000','1')

    def test_events(self):
        self.do()
        v=self.a.v
        event,cid,n=v.db.execute('SELECT id,cid,n FROM fills LIMIT 1').fetchone()
        self.assertFalse(v.fill(cid,n,event))
        self.assertRaises(ValueError,v.fill,cid,'999',event)
        self.a.reconcile()

    def test_position_mismatch(self):
        self.do()
        with self.a.v.db:
            self.a.v.db.execute("UPDATE positions SET n='10'")
        self.assertRaisesRegex(ValueError,'position mismatch',self.a.reconcile)
        self.assertTrue(self.a.stop.exists())

    def test_ledger_drift(self):
        self.do()
        with self.a.db:
            self.a.db.execute("UPDATE events SET fee='0'")
        self.assertRaisesRegex(ValueError,'fill drift',self.a.reconcile)

    def test_stop(self):
        self.a.stop.touch()
        self.assertRaises(ValueError,self.do)
        self.assertEqual(self.a.v.posts,0)

    def test_signature(self):
        self.assertEqual(signature(b'synthetic-only','2000-01-01T00:00:00.000Z','GET','/api/v5/trade/order?instId=BTC-USDT-SWAP',''),
                         'zH2ccfXsP8w2vW0jl3GwZtP7lKW0BWTwNOqtSd+Gvso=')

    def test_public_loop_without_network(self):
        t,b,m=self.bars[0]
        root=pathlib.Path(self.tmp.name)
        with patch.object(app,'ROOT',root),patch.object(forward,'snapshot',return_value=(t,b,m)),patch.object(app.time,'time',return_value=(t+H+90000)/1000),patch.object(app.time,'sleep',side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt,app.watch)
            self.assertRaises(KeyboardInterrupt,app.watch)
        a=App(root/'public_paper',m)
        self.addCleanup(a.close)
        self.assertEqual(a.reconcile()['fills'],4)

    def test_429_latch(self):
        root=pathlib.Path(self.tmp.name)
        with patch.object(app,'ROOT',root),patch.object(forward,'snapshot',side_effect=ValueError('HTTP 429')) as mock,patch.object(app.time,'time',return_value=90):
            self.assertRaises(ValueError,app.watch)
            self.assertRaises(RuntimeError,app.watch)
            self.assertEqual(mock.call_count,1)

    def test_cash_drift(self):
        self.do()
        a=self.a.state()
        a['cash']+=1
        with self.a.db:
            self.a.db.execute('UPDATE bars SET state=?',(app.dump(a),))
        self.assertRaisesRegex(ValueError,'balance mismatch',self.a.reconcile)

    def test_contract_drift(self):
        self.do()
        self.a.spec=dict(self.spec)
        self.a.spec['BTC']=(1,1,1,1,1)
        self.assertRaisesRegex(ValueError,'contract drift',self.a.reconcile)

    def test_confirmed(self):
        with patch.object(forward,'get',return_value=[['0','1','2','1','2','0']]):
            self.assertRaises(KeyError,forward.rows,'unused',1,0)

    def test_catastrophe(self):
        self.do()
        t,b,_=copy.deepcopy(self.bars[1])
        for row in b.values():
            row[2]*=.4
            row[3]*=1.6
        self.assertEqual(self.a.apply(t,b,t+H,t+H),'halt')
        self.assertFalse(self.a.v.positions())
        self.assertTrue(self.a.state()['stop'])

if __name__=='__main__':
    unittest.main()
