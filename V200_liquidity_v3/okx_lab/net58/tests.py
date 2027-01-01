import sys,pathlib,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from replay_net import *

class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load()
        cls.signals=predictions()
        cls.r,cls.days,cls.months,cls.trades=simulate(cls.data,cls.signals,'dynamic',*PERIODS[1][1:])
    def test_folds(self):
        a=rows('folds.csv')
        self.assertEqual(len(a),52)
        self.assertTrue(all(int(x['last_label'])<int(x['cut']) for x in a))
        self.assertEqual(int(a[-4]['training_symbols']),58)
    def test_future(self):
        m=self.data['BTC']
        t=hour(date(2025,1,1))+2
        j,x,k,y,*rest=m
        def inputs(a):
            return features({'BTC':(j,a)},t+1)[2][-1]
        b=x.copy()
        b[t-j:,:4]*=2
        np.testing.assert_array_equal(inputs(x),inputs(b))
        b[:t-j+4]=x[:t-j+4]
        changed=(j,b,k,y,*rest)
        np.testing.assert_array_equal(exit_inputs(m,t),exit_inputs(changed,t))
        self.assertNotEqual(label(m,t,1,8),label(changed,t,1,8))
        self.assertFalse(any('hold' in key for z in self.signals[0][t].values() for key in z))
    def test_funding(self):
        m=(0,None,0,np.ones((10,4)),{8:.001},8)
        self.assertEqual(funding(m,8,-1),(-.001,1,0))
        self.assertEqual(funding(m,4,-1,True),(.0002,0,1))
        self.assertEqual(funding(m,4,1),(.0001,0,1))
    def test_labels(self):
        for a in self.trades:
            if a['reason']=='risk':continue
            t=hour(date.fromisoformat(a['day']))+a['h']
            y=label(self.data[a['symbol']],t,1 if a['qty']>0 else -1,a['exit']-a['entry'])
            self.assertAlmostEqual(y,a['net']/abs(a['qty']*a['entry_px']))
            self.assertEqual(a['reason']=='early',a['extra']<=0)
    def test_halt(self):
        self.assertTrue(self.r['halt'] and self.r['mdd']>=.12)
        self.assertEqual(self.r['last'],self.days[-1]['day'])
        self.assertAlmostEqual(sum(x['net'] for x in self.months),self.r['net'])
        self.assertEqual(self.r,simulate(self.data,self.signals,'dynamic',*PERIODS[1][1:])[0])
    def test_missing(self):
        with self.assertRaisesRegex(ValueError,'missing'):
            simulate(self.data,({},{}),'dynamic',*PERIODS[1][1:])

def diagnostics():
    for m in MODES:
        a=[float(x['ret']) for x in rows('reset.csv') if x['mode']==m]
        print(m,len(a),sum(v>0 for v in a),statistics_mean(a),max(a))
    a=Audit.trades
    for group in ['up','mixed','down']:
        z=[x for x in a if x['regime']==group]
        print(group,len(z),sum(x['net'] for x in z))
    def value(x):return x['net']/abs(x['qty']*x['entry_px'])
    def key(x):return x['day'],x['h'],x['symbol'],x['side']
    fixed={key(x):value(x) for x in simulate(Audit.data,Audit.signals,'specialist',*PERIODS[1][1:])[-1] if x['reason']=='normal'}
    delta=[value(x)-fixed[key(x)] for x in a if x['reason']=='early' and key(x) in fixed]
    print('early vs fixed',len(delta),sum(x>0 for x in delta),statistics_mean(delta))
    print('days >=3%,5%',*[sum(x['ret']>=r for x in Audit.days) for r in (.03,.05)])
    observed=0.
    for x in a:
        t=hour(date.fromisoformat(x['day']))+x['h']
        for u in range(t+2,t+x['exit']-x['entry']+1):
            cost,obs,_=funding(Audit.data[x['symbol']],u,1 if x['qty']>0 else -1)
            observed+=abs(x['qty'])*cost*obs
    print('funding observed/estimated',observed,Audit.r['funding']-observed)
if __name__=='__main__':
    result=unittest.main(exit=False,verbosity=2)
    if not result.result.wasSuccessful():sys.exit(1)
    diagnostics()
