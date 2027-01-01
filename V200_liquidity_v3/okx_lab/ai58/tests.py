import sys,pathlib,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from backtest import *
class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load()
        cls.pred=forecasts()
    def test_prefix(self):
        t,s,x=features(self.data,hour(END))
        for cutoff in (hour(date(2024,1,1)),hour(date(2025,8,1)),hour(date(2026,11,1))):
            trimmed={key:(j,a[:max(0,cutoff-j)],k,b[:max(0,cutoff-k)],{u:r for u,r in f.items() if u<cutoff},first,spec,listed)
                     for key,(j,a,k,b,f,first,spec,listed) in self.data.items()}
            at,an,ax=features(trimmed,cutoff)
            np.testing.assert_array_equal(t[t<cutoff],at)
            np.testing.assert_array_equal(s[t<cutoff],an)
            np.testing.assert_allclose(x[t<cutoff],ax,atol=1e-14,rtol=1e-14)
    def test_first(self):
        t,s,x=features(self.data,hour(END))
        self.assertEqual(len(set(s)),58)
        for name in set(s):
            i=np.flatnonzero(s==name)[0]
            j,a,*_=self.data[name]
            n=t[i]-1-j
            self.assertGreaterEqual(n,168)
            self.assertAlmostEqual(x[i,5],a[n,3]/a[n-168,3]-1)
    def test_split(self):
        rows=read('folds.csv')
        self.assertEqual(len(rows),13)
        for r in rows:
            self.assertLess(int(r['last_label_hour']),hour(date.fromisoformat(r['begin'])))
        self.assertEqual(sum(map(len,self.pred.values())),sum(int(r['test_rows']) for r in rows))
    def test_exposure(self):
        for t in sorted(self.pred)[::7]:
            a=enter(self.data,choose(self.data,self.pred[t],t),t,10000,.0005)
            self.assertNotIn('INIT',a)
            self.assertTrue(all(abs(x['q']*x['entry'])<=1000.001 for x in a.values()))
            self.assertLessEqual(len(a),4)
    def test_costs(self):
        for r in read('trades.csv'):
            self.assertGreaterEqual(float(r['slippage']),0)
            self.assertEqual(int(r['signal'])+1,int(r['entry_hour']))
            self.assertLessEqual(int(r['exit_hour']),23)
            self.assertAlmostEqual(float(r['gross'])-sum(float(r[k]) for k in ('fees','funding','slippage')),float(r['net']))
    def test_halt(self):
        for r in read('summary.csv'):
            days=[x for x in read('daily.csv') if x['period']==r['period'] and x['stress']==r['stress']]
            self.assertAlmostEqual(float(days[-1]['equity'])-10000,float(r['net']))
            self.assertFalse(any(x['halt']=='True' for x in days[:-1]))
            self.assertEqual(days[-1]['halt'],r['halt'])
    def test_repeat(self):
        for r in read('summary.csv'):
            if r['period']!='evaluation':continue
            a=simulate(self.data,self.pred,date(2025,1,1),date(2026,12,1),r['stress']=='True')[0]
            self.assertAlmostEqual(a['net'],float(r['net']))
            self.assertAlmostEqual(a['mdd'],float(r['mdd']))
    def test_forecast_valid(self):
        self.assertTrue(all(0<=p<=1 and math.isfinite(mu) for a in self.pred.values() for _,p,mu,_,_ in a))
        self.assertFalse(any(x['approved']=='True' for x in read('decision.csv')))
if __name__=='__main__':unittest.main()
