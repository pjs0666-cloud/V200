import sys,pathlib,tempfile,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from guard import *
from adapter import PrivateHTTPS
import time
class TimedGuard(Guard):
    def cycle(self,*args,**kwargs):
        kwargs.setdefault('asof',time.time())
        return super().cycle(*args,**kwargs)
Guard=TimedGuard
BTC='BTC-USDT-SWAP'
ETH='ETH-USDT-SWAP'
marks={BTC:'50000',ETH:'2000'}
entry=('bar1BTC',BTC,'buy','1','50000',False)
exit_order=('bar2BTC',BTC,'sell','1','50000',True)

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=tmp.name
        self.ex=MockHTTP()
        self.g=Guard(self.path,self.ex)
    def restart(self):
        return Guard(self.path,self.ex)
    def test_block(self):
        self.assertRaises(PermissionError,V5(PrivateHTTPS()).snapshot)
        self.assertRaises(PermissionError,V5().snapshot)
        self.assertRaises(PermissionError,V5().place,{})
        self.assertRaises(ValueError,Guard,self.path,object())
    def test_stale(self):
        self.assertRaisesRegex(ValueError,'stale',self.g.cycle,marks,entry,asof=time.time()-61)
        self.assertEqual(self.ex.posts,0)
    def test_gross(self):
        pos={s:D('3300')/D(SPEC[s]['ctVal']) for s in sorted(SYMS)[:4]}
        with closing(sqlite3.connect(self.g.file)) as db:
            self.assertRaisesRegex(ValueError,'gross',self.g._risk,db,pos,D(10000),dict.fromkeys(pos,'1'))
            self.assertRaisesRegex(ValueError,'count',self.g._risk,db,dict.fromkeys(SYMS,1),D(10000),{})
    def test_roundtrip(self):
        self.assertEqual(self.g.cycle(marks,entry),'FILLED')
        self.assertEqual(self.restart().cycle(marks,entry),'DUPLICATE')
        self.assertEqual(self.ex.posts,1)
        self.assertEqual(self.g.cycle(marks,exit_order),'FILLED')
        self.assertEqual(self.ex.pos[BTC],0)
        self.assertEqual(self.restart().cycle(marks),'SYNCED')
        p=json.loads(next(c[2] for c in self.ex.calls if c[0]=='POST'))
        self.assertEqual(len(p['clOrdId']),32)
        self.assertEqual(p['tdMode'],'cross')
        self.assertEqual(p['posSide'],'net')
    def test_multi(self):
        self.g.cycle(marks,entry)
        self.g.cycle(marks,('eth',ETH,'sell','1','2000',False))
        self.assertEqual(self.ex.pos,{BTC:1,ETH:-1})
    def test_timeout_after(self):
        self.ex.mode='timeout_after'
        self.assertRaises(TimeoutError,self.g.cycle,marks,entry)
        self.assertEqual(self.restart().cycle(marks,entry),'HALTED')
        self.assertEqual(self.ex.posts,1)
        with closing(sqlite3.connect(self.g.file)) as db:
            self.assertEqual(db.execute('SELECT state FROM intent').fetchone()[0],'filled')
    def test_uncertain(self):
        for mode in ('timeout_before','http','reject','api','bad','partial'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as folder:
                ex=MockHTTP()
                ex.mode=mode
                self.assertRaises((ValueError,TimeoutError),Guard(folder,ex).cycle,marks,entry)
                self.assertRaises((ValueError,KeyError),Guard(folder,ex).cycle,marks,entry)
                self.assertTrue((Path(folder)/'STOP').exists())
                self.assertEqual(ex.posts,1)
    def test_drift(self):
        self.g.cycle(marks,entry)
        self.ex.pos[BTC]=D(2)
        self.assertRaisesRegex(ValueError,'drift',self.restart().cycle,marks,exit_order)
    def test_pending(self):
        self.ex.pending=[{'ordId':'1'}]
        self.assertRaisesRegex(ValueError,'pending',self.g.cycle,marks,entry)
    def test_spec(self):
        for p,n in [('50000.01','1'),('50000','.001'),('NaN','1'),('50000','100000001')]:
            self.assertRaises(ValueError,validate,BTC,D(p),D(n))
    def test_loss(self):
        self.ex.eq=D(9700)
        self.assertRaisesRegex(ValueError,'loss',self.g.cycle,marks,entry)
        self.ex.eq=D(10000)
        self.assertEqual(self.restart().cycle(marks,entry),'HALTED')
    def test_peak(self):
        self.ex.eq=D(12000)
        self.g.cycle(marks)
        self.ex.eq=D(10500)
        self.assertRaisesRegex(ValueError,'loss',self.restart().cycle,marks,entry)
    def test_stop(self):
        self.g.stop()
        self.assertEqual(self.restart().cycle(marks,entry),'HALTED')
        self.assertEqual(self.ex.posts,0)
    def test_reduce(self):
        self.assertRaisesRegex(ValueError,'reduce',self.g.cycle,marks,exit_order)
    def test_size(self):
        self.assertRaisesRegex(ValueError,'symbol',self.g.cycle,marks,('x',BTC,'buy','8','50000',False))
    def test_collision(self):
        self.g.cycle(marks,entry)
        self.assertRaisesRegex(ValueError,'conflicting',self.g.cycle,marks,('bar1BTC',BTC,'buy','2','50000',False))
    def test_price(self):
        self.assertRaisesRegex(ValueError,'collar',self.g.cycle,marks,('x',BTC,'buy','1','52000',False))

if __name__=='__main__':
    unittest.main()
