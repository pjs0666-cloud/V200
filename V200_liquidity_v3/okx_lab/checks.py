import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from forward import *
import tempfile,unittest
from unittest.mock import patch

class Test(unittest.TestCase):
    def test_quotes(self):
        for bid,ask in [(100,99),(100,101),(0,0)]:
            self.assertRaises(ValueError,quote,dict(bidPx=bid,askPx=ask,last=100),1)
        self.assertEqual(quote(dict(bidPx=100,askPx=100.1,last=100),-1),100.1)
    def test_reserve(self):
        self.run_at(0)
        for b in self.b.values():
            b[2:4]=[97.73,102.27]
        self.assertFalse(self.run_at(1)['pos'])
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/'state.db'
        self.m={s:(1,.01,.01,.01,100000) for s in S}
        self.b={s:[[100+i*.01*j for j in range(25)],100,100,100,100,100,0] for i,s in enumerate(S)}
    def run_at(self,i):
        return poll(self.db,lambda a:(i*H,self.b,self.m))
    def test_restart(self):
        a=self.run_at(0)
        self.assertEqual(len(a['pos']),4)
        self.assertTrue(0<a['lev']<=1.25)
        self.assertEqual(self.run_at(0),'duplicate')
        self.assertEqual(self.run_at(1)['pos'],a['pos'])
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('select count(*) from journal').fetchone()[0],2)
    def test_gap(self):
        self.run_at(0)
        self.assertRaisesRegex(ValueError,'gap',self.run_at,2)
        self.assertRaisesRegex(ValueError,'latched',self.run_at,1)
    def test_invalid(self):
        self.b['ETH'][1]=float('nan')
        self.assertRaises(ValueError,self.run_at,0)
        self.assertRaisesRegex(ValueError,'latched',self.run_at,0)
    def test_network(self):
        with patch('forward.get',side_effect=TimeoutError):
            self.assertRaises(TimeoutError,poll,self.db)
        self.assertRaisesRegex(ValueError,'latched',self.run_at,0)
    def test_stop(self):
        self.run_at(0)
        for b in self.b.values():
            b[2:4]=[80,120]
        a=self.run_at(1)
        self.assertTrue(a['stop'] and not a['pos'])
        self.assertRaisesRegex(ValueError,'risk halt',self.run_at,2)
    def test_daily(self):
        self.run_at(0)
        for b in self.b.values():
            b[2:4]=[96,104]
        a=self.run_at(1)
        self.assertFalse(a['pos'] or a['stop'])
        self.assertFalse(self.run_at(2)['pos'])
    def test_cost(self):
        a=self.run_at(0)
        self.assertEqual(sum(q>0 for q,e in a['pos'].values()),2)
        for i in range(1,23):
            a=self.run_at(i)
        self.assertEqual(a['fills'],8)
        self.assertLess(a['cash'],10000-a['fees'])
    def test_vol(self):
        a=initial()
        step(a,0,self.b,self.m)
        for b in self.b.values():
            b[0]=[100+5*(i%2) for i in range(25)]
        z=initial()
        step(z,0,self.b,self.m)
        self.assertLess(z['lev'],a['lev'])

if __name__=='__main__':
    unittest.main()
