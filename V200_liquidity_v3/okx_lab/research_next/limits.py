"""Diagnostic only, never used to build signals."""
import sys,pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from research import *

def loose_bound(high,low):
    # Allow highs/lows in any order even in the same instrument on both sides.
    ratios=high/low
    return .45*(max(ratios)-1)+.45*(1-1/max(ratios))

def main():
    bars={}
    for s in S:
        a=ft.read_table(DATA/(s+'_USDT_USDT-1h-futures.feather'))
        t=a[0].cast('int64').to_numpy()
        check(t[0]==1672531200000 and np.all(np.diff(t)==3600000),'time')
        bars[s]=np.column_stack((a['high'].to_numpy(),a['low'].to_numpy()))
    with (R/'bound.csv').open() as f:
        rows=list(csv.DictReader(f))
    result={}
    for row in rows:
        i=hour(date.fromisoformat(row['day']))
        high=np.array([bars[s][i:i+24,0].max() for s in S])
        low=np.array([bars[s][i:i+24,1].min() for s in S])
        check(np.all(high>=low) and np.all(low>0),'price')
        wide=loose_bound(high,low)
        check(wide+1e-10>=float(row['bound6h']),'range')
        key=row['day'][:7]
        a=result.setdefault(key,dict(month=key,days=0,fixed_6h=0,fixed_2h=0,anytime_24h=0))
        a['days']+=1
        a['fixed_6h']+=int(float(row['bound6h'])>=.05)
        a['fixed_2h']+=int(float(row['bound2h'])>=.05)
        a['anytime_24h']+=int(wide>=.05)
    write('monthly_bounds.csv',list(result.values()))
    print('months',len(result),'days',sum(a['days'] for a in result.values()))
    for k in ('fixed_6h','fixed_2h','anytime_24h'):
        print(k,sum(a[k] for a in result.values()),max(a[k] for a in result.values()),sum(a[k]>=15 for a in result.values()))
if __name__=='__main__':
    main()
