from pathlib import Path
import numpy as np, pyarrow.feather as ft
from datetime import datetime, timezone
import csv, hashlib, json
out=Path(__file__).resolve().parent
lab=out.parents[1]
root=Path.home()/'OKX_V160/user_data/data/okx/futures'
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(name,items):
    with (out/name).open('x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]))
        w.writeheader();w.writerows(items)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def require(b):
    if not b:raise ValueError('audit failed')
plans={s:digest(lab/s/'PLAN.md') for s in ('gate58','net58','pair58')}
ledger=lab/'pair58/ledger.csv'
rows=[r for r in read(ledger) if r['period']=='evaluation' and r['stress']=='False']
for r in rows:
    r['ts']=int(datetime.fromisoformat(r['day']).replace(tzinfo=timezone.utc).timestamp()*1000)
symbols=sorted(p.name.split('_')[0] for p in root.glob('*_USDT_USDT-1h-futures.feather'))
require(len(set(symbols))==len(symbols)==58)
files=[]
for s in symbols:
    for kind,n in [('5m-futures',5),('15m-futures',15),('1h-futures',60),('1h-mark',60),('1h-funding_rate',60)]:
        p=root/(s+'_USDT_USDT-'+kind+'.feather')
        a=ft.read_table(p)
        require(str(a[0].type)=='timestamp[ms, tz=UTC]')
        t=a[0].cast('int64').to_numpy()
        dt=n*60000
        require(len(t)>0 and np.all(np.diff(t)>0) and np.all(t%dt==0))
        v=a['close'].to_numpy() if kind.endswith('futures') else a[1].to_numpy()
        require(np.isfinite(v).all())
        files.append(dict(symbol=s,file=p.name,rows=len(t),first_ms=t[0],last_ms=t[-1],intervals_over_step=int((np.diff(t)>dt).sum()),sha256=digest(p)))
        if kind.endswith('futures'):
            for r in rows:
                if r['symbol']!=s:continue
                for k in ('entry','exit'):
                    u=r['ts']+int(r[k])*3600000-dt
                    i=np.searchsorted(t,u)
                    require(i<len(t) and t[i]==u)
                    r[k+str(n)]=float(v[i])
save('files.csv',files)
pairs=[]
for a,b in zip(rows[::2],rows[1::2],strict=True):
    require(a['day']==b['day'] and a['h']==b['h'] and a['side']=='long' and b['side']=='short')
    net=ret=pred=0.
    for r in (a,b):
        q=float(r['qty']);x=float(r['entry_px']);y=float(r['exit_px'])
        pnl=q*(y-x)-abs(q)*(x+y)*.0005-float(r['funding'])
        require(abs(pnl-float(r['net']))<1e-7)
        if r['reason']=='normal':require(abs(q*(r['exit60']-r['entry60'])-float(r['gross']))<1e-7)
        net+=pnl;ret+=pnl/abs(q*x)/2;pred+=float(r['pred'])/2
    pairs.append(dict(day=a['day'],hour=a['h'],long=a['symbol'],short=b['symbol'],reason=a['reason'],net=net,forecast=pred,realized=ret,error=ret-pred,
        max_close_gap=max(abs(r['entry'+n]/r['entry60']-1) for r in (a,b) for n in ('5','15'))))
save('pairs.csv',pairs)
total=sum(p['net'] for p in pairs)
require(abs(total-float(read(lab/'pair58/summary.csv')[0]['net']))<1e-6)
stats={}
for group in ('all','normal'):
    z=[p for p in pairs if group=='all' or p['reason']==group]
    stats[group]=dict(count=len(z),**{k:float(np.mean([p[k] for p in z])) for k in ('forecast','realized','error')})
report=dict(run='manual offline',utc=datetime.now(timezone.utc).isoformat(),plans=plans,ledger=digest(ledger),root=str(root),symbols=len(symbols),files=len(files),net=total,stats=stats,max_gap=max(p['max_close_gap'] for p in pairs),approved=False)
with (out/'report.json').open('x') as f:json.dump(report,f,indent=2)
print(len(files),len(pairs),total,stats,report['max_gap'])
