import csv,math
from pathlib import Path
from collections import defaultdict
root=Path(__file__).resolve().parent
def read(name):
    with (root/name).open() as f:
        return list(csv.DictReader(f))
def check(condition):
    if not condition:
        raise ValueError('inconsistent results')
events=read('funding_events.csv')
unique=set()
for e in events:
    key=tuple(e[k] for k in ('period','strategy','symbol','utc'))
    check(key not in unique)
    unique.add(key)
    if e['source']=='missing':
        check(not e['observed_rate'] and not e['observed_cost'])
    else:
        check(math.isclose(float(e['observed_cost']),float(e['signed_usdt'])*float(e['observed_rate'])))
for r in read('control_summary.csv')+read('kc_summary.csv'):
    items=[e for e in events if e['period']==r['period'] and e['strategy']==r.get('strategy','KC')]
    check(math.isclose(sum(float(e['prior_cost']) for e in items),float(r.get('funding_cost',r.get('funding'))),abs_tol=1e-7))
for r in read('funding_coverage.csv'):
    check(int(r['expected'])==sum(int(r[k]) for k in ['zip_count','feather_count','missing'])-int(r['both']))
for r in read('funding_comparison.csv'):
    check(int(r['events'])==int(r['matched'])+int(r['missing']))
    if int(r['matched']):
        check(math.isclose(float(r['pnl_difference']),float(r['prior_matched'])-float(r['actual_matched']),abs_tol=1e-9))
    else:
        check(not r['actual_matched'])
print('Verified funding events, missing fields, original cost totals, coverage and differences',len(unique))
