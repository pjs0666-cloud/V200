import sys,pathlib,unittest
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from research import *

def rows(name):
    with (R/name).open() as f:
        return list(csv.DictReader(f))

class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bars,cls.spec=load()
    def test_prefix(self):
        for d in (date(2023,1,9),date(2024,6,1),date(2025,9,4),date(2026,11,30)):
            i=hour(d)
            self.assertEqual(features(self.bars,i),features({s:a[:i] for s,a in self.bars.items()},i))
    def test_full_prefix(self):
        start=date(2025,1,1)
        end=start+timedelta(days=45)
        cache={i:features(self.bars,i) for i in range(hour(start),hour(end),24)}
        prefix={s:a[:hour(end)] for s,a in self.bars.items()}
        for name in NAMES:
            a=run(self.bars,self.spec,cache,name,start,end)
            self.assertEqual(a,run(prefix,self.spec,cache,name,start,end))
    def test_risk(self):
        for i in range(hour(SPLITS[0][1]),hour(END),24):
            f=features(self.bars,i)
            for name in NAMES[1:]:
                w=weights(f,name)
                self.assertLessEqual(sum(abs(x) for x in w.values()),.900001)
                self.assertTrue(all(abs(x)<=.35 for x in w.values()))
                if w:
                    self.assertEqual(sum(x>0 for x in w.values()),2)
                    self.assertEqual(sum(x<0 for x in w.values()),2)
    def test_costs(self):
        for x in rows('summary.csv'):
            self.assertAlmostEqual(float(x['gross'])-float(x['slippage_ticks'])-float(x['fees']),float(x['net']))
        self.assertTrue(all(float(x['slippage_ticks'])>=0 for x in rows('ledger.csv')))
    def test_ref(self):
        a=rows('baseline_check.csv')
        self.assertEqual(len(a),61)
        self.assertTrue(all(abs(float(x['delta']))<.01 and bool(x['halt'])==bool(x['previous_stop']) for x in a))
    def test_stop(self):
        a=rows('daily.csv')
        for j,x in enumerate(a[:-1]):
            if x['halt']:
                self.assertNotEqual((x['period'],x['strategy']),(a[j+1]['period'],a[j+1]['strategy']))
    def test_oracle(self):
        bound={x['day']:float(x['bound6h']) for x in rows('bound.csv')}
        self.assertEqual(len(bound),699)
        for x in rows('daily.csv'):
            if x['period']=='evaluation' and x['strategy']!='MOM' and x['reason']=='scheduled':
                self.assertLessEqual(float(x['ret']),bound[x['day']]+1e-9)
    def test_no_promote(self):
        self.assertEqual(rows('selection.csv')[0]['pick'],'NONE')
        self.assertFalse(any(float(x['net'])>0 and not x['halt'] and int(x['entry_days'])>=30 for x in rows('summary.csv')
                          if x['period']=='selection' and x['scenario']=='base8' and x['strategy']!='MOM'))

if __name__=='__main__':
    unittest.main()
