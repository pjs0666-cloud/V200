import sys,pathlib,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from run import *
def rows(name):
    with (ROOT/name).open() as f:
        return list(csv.DictReader(f))
class Checks(unittest.TestCase):
    def test_cut(self):
        u,_=read()
        for i in [169,9000,18000,33000]:
            truncated={s:(j,x[:max(i-j,0)]) for s,(j,x) in u.items()}
            self.assertEqual(past(u,i),past(truncated,i))
        self.assertNotIn('new',past({'new':(1,np.ones(170))},169))
    def test_gate(self):
        r={i:1 if i>=5 else -1 for i in range(10)}
        self.assertTrue(allow('TREND',None,r,list(r)))
        self.assertFalse(allow('TREND',None,r,list(reversed(r))))
        self.assertFalse(allow('MWF',date(2025,1,5),{},[]))
    def test_choice(self):
        self.assertIsNone(choose([dict(roundtrips=39,net=100,mdd=0)]))
        self.assertEqual(rows('choice.csv')[0]['accepted'],'False')
    def test_reconcile(self):
        m=rows('monthly.csv')
        d=rows('daily.csv')
        self.assertEqual(len(m),47*3)
        for r in rows('summary.csv'):
            def subset(a):
                return [x for x in a if (x['period'],x['strategy'])==(r['period'],r['strategy'])]
            self.assertAlmostEqual(sum(float(x['net']) for x in subset(m)),float(r['net']))
            self.assertEqual(sum(int(x['roundtrips']) for x in subset(m)),int(r['roundtrips']))
            self.assertEqual(sum(float(x['ret'])>=.05 for x in subset(d)),int(r['hits']))
            self.assertTrue(all(int(x['roundtrips'])==0 for x in subset(d) if r['stop'] and x['day']>r['stop']))
    def test_reference(self):
        r=rows('summary.csv')[3]
        self.assertAlmostEqual(float(r['net']),-880.17,2)
if __name__=='__main__':
    unittest.main()
