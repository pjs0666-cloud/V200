import pathlib,sys,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from online import *
def read(name):
    with (R/(name+'.csv')).open() as f:return list(csv.DictReader(f))
class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load()
        cls.events=signals(cls.data)
    def test_prefix(self):
        end=date(2025,10,1)
        small={s:(j,x[:max(0,index(end)-j)],k,y[:max(0,index(end)-k)],{t:r for t,r in f.items() if t<index(end)},first,m,listed)
               for s,(j,x,k,y,f,first,m,listed) in self.data.items()}
        partial=signals(small)
        self.assertEqual(partial,{t:v for t,v in self.events.items() if t<index(end)})
        a=learn(small,partial,end)[1]
        b=learn(self.data,self.events,END)[1]
        self.assertEqual(a,[x for x in b if x['day']<str(end)])
    def test_accounting(self):
        for file in ['summary','online_summary']:
            for x in read(file):
                self.assertAlmostEqual(float(x['gross'])-sum(float(x[k]) for k in ['slip_ticks','fees','funding']),float(x['net']))
    def test_history(self):
        self.assertTrue(all(r['latest']<r['day'] for r in read('online_signals')))
    def test_cost(self):
        for r in read('trades')+read('online_trades'):
            self.assertGreaterEqual(float(r['slip_ticks']),0)
            self.assertLessEqual(int(r['exit_hour']),22)
            self.assertEqual(int(r['entry_hour'])-int(r['signal_end']),1)
            self.assertGreater(float(r['fees']),0)
    def test_stop(self):
        for rows in [read('days'),read('online_days')]:
            for r,v in zip(rows,rows[1:]):
                if r['stopped']=='True':
                    self.assertNotEqual((r['period'],r['strategy'],r.get('bp')),(v['period'],v['strategy'],v.get('bp')))
    def test_decision(self):
        self.assertEqual(read('decision')[0]['pass_all'],'False')
        self.assertEqual(read('decision')[0]['live'],'False')
    def test_stress(self):
        self.assertGreater(px(100,1,.01,.001),px(100,1,.01,.0005))
        self.assertLess(px(100,-1,.01,.001),px(100,-1,.01,.0005))
if __name__=='__main__':unittest.main()
