import csv,datetime as dt,tempfile,unittest
from pathlib import Path
from acceptance import audit
class Gate(unittest.TestCase):
    def run_case(self, start, end, returns, skip=None):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'daily.csv'
            with p.open('w',newline='') as f:
                w=csv.writer(f);w.writerow(['date','return_pct']);d=start
                while d<=end:
                    if d!=skip:w.writerow([d,returns(d)])
                    d+=dt.timedelta(days=1)
            return audit(p)
    def test_three_months(self):
        r=self.run_case(dt.date(2026,1,1),dt.date(2026,3,31),lambda d:5 if d.day<=15 else 0)
        self.assertTrue(r['numerical_gate']); self.assertEqual(r['longest_target_month_streak'],3)
    def test_partial_month(self):
        r=self.run_case(dt.date(2026,1,1),dt.date(2026,3,15),lambda d:5)
        self.assertFalse(r['numerical_gate']);self.assertFalse(r['months']['2026-03']['complete'])
    def test_missing_day(self):
        with self.assertRaises(ValueError): self.run_case(dt.date(2026,1,1),dt.date(2026,1,31),lambda d:0,dt.date(2026,1,3))
    def test_loss_month(self):
        r=self.run_case(dt.date(2026,1,1),dt.date(2026,3,31),lambda d:5 if d.day<=15 else -10)
        self.assertFalse(r['numerical_gate'])
if __name__=='__main__': unittest.main()
