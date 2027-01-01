from pathlib import Path
from datetime import date,timedelta
from collections import defaultdict
import csv,math
import pyarrow.feather as ft
import numpy as np
R=Path(__file__).resolve().parent
def read(file):
    with (R.parent/file).open() as f:return list(csv.DictReader(f))
def save(name,rows):
    with (R/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
def check(flag):
    if not flag:raise ValueError('audit failed')
summary=[]
monthly=[]
def stats(name,entries):
    m=defaultdict(list)
    for day,r in entries:
        m[day[:7]].append(r)
    groups=[]
    for month,values in m.items():
        groups.append(dict(series=name,month=month,days=len(values),hits3=sum(v>=.03 for v in values),
                           hits5=sum(v>=.05 for v in values),best=max(values)))
    monthly.extend(groups)
    row=dict(series=name,days=len(entries),hits3=sum(x['hits3'] for x in groups),hits5=sum(x['hits5'] for x in groups),
        best=max(x['best'] for x in groups),max_month3=max(x['hits3'] for x in groups),
        pass_months=sum(x['hits3']>=15 for x in groups))
    summary.append(row)
    print(name,row['days'],row['hits3'],row['hits5'],round(100*row['best'],3),row['max_month3'],row['pass_months'])
for file in ('research_next','limited'):
    rows=read(file+'/daily.csv')
    for name in sorted({x['strategy'] for x in rows}):
        a=[x for x in rows if x['period']=='evaluation' and x['strategy']==name]
        prev=10000
        for x in a:
            check(abs(float(x['equity'])/prev-1-float(x['ret']))<1e-9)
            prev=float(x['equity'])
        stats(file+'_'+name,[(x['day'],float(x['ret'])) for x in a])
for file,key in [('execution/kc_evaluation.csv','date'),('integrated/replay/days.csv','utc')]:
    stats(file,[(x[key],float(x['ret'])) for x in read(file)])
stats('monthly_reset',[(x['date'],float(x['ret'])) for path in sorted(R.parent.glob('202[456]-??.csv')) if path.stem<'2026-12' for x in read(path.name)])
D=Path.home()/'OKX_V160/user_data/data/okx/futures'
start=date(2025,1,1)
n=(date(2026,12,1)-start).days
series=[]
for s in 'BTC ETH SOL XRP DOGE ADA'.split():
    a=ft.read_table(D/(s+'_USDT_USDT-1h-futures.feather'))
    t=a[0].cast('int64').to_numpy()
    i=np.searchsorted(t,1735689600000)
    check(np.array_equal(t[i-1:i+n*24],1735689600000+np.arange(-1,n*24)*3600000))
    series.append(a['close'].to_numpy()[i-1:i+n*24])
prices=np.column_stack(series)
ref=read('research_next/bound.csv')
check(len(ref)==n and np.isfinite(prices).all() and (prices>0).all())
out=[]
for i in range(n):
    p=prices[i*24:i*24+25]
    day=str(start+timedelta(days=i))
    check(day==ref[i]['day'])
    def calc(a,b):
        z=np.sort(b/a-1,axis=-1)
        loose=.45*(np.maximum(z[...,-1],0)-np.minimum(z[...,0],0))
        tight=.35*(np.maximum(z[...,-1],0)-np.minimum(z[...,0],0))+.1*(np.maximum(z[...,-2],0)-np.minimum(z[...,1],0))
        return loose,tight
    six,tight=calc(p[1],p[7])
    two,_=calc(p[1],p[3])
    check(abs(six-float(ref[i]['bound6h']))<1e-10 and abs(two-float(ref[i]['bound2h']))<1e-10)
    out.append(dict(day=day,fixed6=six,fixed2=two,fixed6_cap35=tight,
                    best6_cap35=max(calc(p[:-6],p[6:])[1])))
for k in list(out[0])[1:]:
    stats(k,[(x['day'],x[k]) for x in out])
save('bounds.csv',out)
save('summary.csv',summary)
save('monthly.csv',monthly)
