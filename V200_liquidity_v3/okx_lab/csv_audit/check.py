import csv,unittest
from pathlib import Path
from decimal import Decimal
ROOT=Path(__file__).resolve().parent
def rows(name):
    with (ROOT/name).open() as f:
        return list(csv.DictReader(f))
class Audit(unittest.TestCase):
    def test_sources(self):
        a=rows('files.csv')
        self.assertEqual(len(a),12)
        self.assertEqual(sum(int(x['rows']) for x in a),945)
        for k in ('duplicates','reverse','missing','empty_realized','rate_diff','fundingRate_vs_feather','realizedRate_vs_feather','realizedRate_vs_public'):
            self.assertTrue(all(x[k]=='0' for x in a))
    def test_alignment(self):
        for s in ('BTC','ETH','SOL'):
            a=[x for x in rows('timestamps.csv') if x['symbol']==s and int(x['rows'])]
            self.assertEqual(len(a),270)
            self.assertEqual(len({x['utc'] for x in a}),270)
            self.assertEqual(sum(int(x['rows']) for x in a),315)
            self.assertEqual(len([x for x in a if x['feather']]),264)
            self.assertEqual([x['utc'][:10] for x in a if not x['feather']],['2026-12-25']*3+['2026-12-26']*3)
            self.assertTrue(all(abs(Decimal(x['realizedRate'])-Decimal(x['replay_snapshot']))<=Decimal('1e-12') for x in a))
    def test_replay(self):
        for s in ('BTC','ETH','SOL'):
            a=[x for x in rows('timestamps.csv') if x['replay']=='True' and x['symbol']==s]
            self.assertEqual(len(a),84)
            self.assertTrue(all(x['replay_snapshot'] for x in a))
            self.assertEqual(sum(bool(x['realizedRate']) for x in a),72)
            self.assertTrue(all(not x['realizedRate'] for x in a if x['utc'][:10]>='2026-12-27'))
if __name__=='__main__':
    unittest.main()
