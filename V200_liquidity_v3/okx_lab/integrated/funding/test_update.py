import sys,pathlib,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from update import *
class Validation(unittest.TestCase):
    def test_conflict(self):
        z={}
        add(z,A,D('.0001'))
        add(z,A,D('.00010'))
        self.assertRaises(ValueError,add,z,A,D('.0002'))
        self.assertRaises(ValueError,add,z,A+1,D('.0001'))
        self.assertRaises(ValueError,add,z,A,D('NaN'))
    def test_grid(self):
        rows=readcsv(ROOT/'coverage.csv')
        for s in S:
            subset=[x for x in rows if x['symbol']==s]
            self.assertEqual([x['time'] for x in subset],[iso(t) for t in range(A,B,STEP)])
            self.assertEqual(sum(not x['rate'] for x in subset),0 if s=='BTC' else 4082)
            self.assertTrue(all((not x['rate'])==(x['source']=='missing') for x in subset))
    def test_missing(self):
        for x in readcsv(ROOT/'fixed_events.csv'):
            if x['source']=='missing':
                self.assertEqual((x['rate'],x['actual_cost']),('',''))
            else:
                self.assertAlmostEqual(float(x['actual_cost']),float(x['signed_usdt'])*float(x['rate']))
        for x in readcsv(ROOT/'mixed_events.csv'):
            if x['source']=='assumption':
                self.assertNotEqual(x['symbol'],'BTC')
                self.assertAlmostEqual(float(x['cost']),abs(float(x['notional']))*.0001)
    def test_totals(self):
        rows=readcsv(ROOT/'rerun.csv')
        self.assertEqual(len(rows),24)
        for x in rows:
            log=readcsv(ROOT/(x['run']+'_events.csv'))
            relevant=[a for a in log if a['strategy']==x['strategy'] and a['period']==x['period']]
            self.assertEqual(len(relevant),int(x['observed'])+int(x['assumed']))
            self.assertAlmostEqual(sum(float(a['cost']) for a in relevant),float(x['funding_cost']))
    def test_months(self):
        rows=readcsv(ROOT/'monthly_coverage.csv')
        self.assertEqual(len(rows),47*6)
        self.assertTrue(all(int(x['known'])+int(x['missing'])==int(x['expected']) for x in rows))
        self.assertEqual(sum(int(x['Feather']) for x in rows if x['symbol']=='BTC'),208)
if __name__=='__main__':
    unittest.main()
