import pandas as pd,numpy as np,json,math
from pathlib import Path
r=Path(__file__).parent
D=Path.home()/'OKX_V160/user_data/data/okx/futures'
spec={x['instId'].split('-')[0]:x for x in json.loads((r/'spec.json').read_text()) if x['instId'].endswith('-USDT-SWAP')}
rates=pd.read_csv(r/'rates.csv',parse_dates=['time'])
H=pd.Timedelta(hours=1)
extra=pd.read_csv(r/'extra_marks.csv',parse_dates=['time']) if (r/'extra_marks.csv').exists() else None
cache={}
def events(s):
 if s in cache:return cache[s]
 h=pd.read_csv(r/(s+'.csv'),parse_dates=['date']).set_index('date')
 m=pd.read_feather(D/(s+'_USDT_USDT-1h-mark.feather')).set_index('date').tz_localize(None)
 a=rates[rates.symbol==s].set_index('time').rate
 marks=m.open
 if extra is not None:marks=marks.combine_first(extra[extra.symbol==s].set_index('time').mark)
 cache[s]=a,marks,h
 return cache[s]
def evaluate(k,stack):
 f=pd.read_csv(r/f'fills{k}_{stack}.csv')
 f['symbol']=f.pair.str.split('/').str[0]
 f['exit']=pd.to_datetime(f.close_date,utc=True).dt.tz_localize(None)
 q=pd.read_csv(r/f'q{k}.csv',parse_dates=['exit'])
 z=f.merge(q,on=['symbol','exit'],validate='1:1')
 assert len(z)==len(f) and (z.trade_duration==240).all()
 assert np.allclose(z.profit_ratio,z.target*np.sign(z.ensemble),atol=1e-8)
 if stack:assert len(z)==len(q)
 orders=[];rejected=[]
 for x in z.sort_values('exit').itertuples():
    s=x.symbol
    t=x.exit-9*H
    if s not in spec:
        rejected.append([s,x.exit,'no spec']);continue
    a,m,h=events(s)
    if t>a.index.max()+8*H or t-4*H<a.index.min()-8*H:
        rejected.append([s,x.exit,'funding outside archive']);continue
    i=a.index.searchsorted(t-4*H,side='right')
    j=a.index.searchsorted(t,side='right')
    if i>0 and j<len(a) and (a.index[i-1:j+1].to_series().diff()>8*H).any():
        rejected.append([s,x.exit,'funding gap']);continue
    fund=proxy=0
    for ts,rate in a.iloc[i:j].items():
        if ts not in m.index:proxy+=1
        fund+=rate*(m.at[ts] if ts in m.index else h.open.at[ts])
    d=spec[s]
    assert np.isclose(h.open.at[t-4*H],x.open_rate,rtol=1e-7,atol=1e-13)
    orders.append((x.exit,s,-1 if x.is_short else 1,x.open_rate,x.close_rate,fund,j-i,proxy,*[float(d[n]) for n in ['tickSz','ctVal','lotSz','minSz','maxMktSz']]))
 pd.DataFrame(rejected,columns=['symbol','exit','reason']).to_csv(r/f'skipped{k}_{stack}.csv',index=False)
 print(k,stack,len(f),len(orders),len(rejected))
 for bps in (0,1,2,3,4,5,10,20):
    balance=10000;last=None;rows=[]
    for t,s,side,o,c,fr,n,proxy,tick,cv,lot,minimum,maximum in orders:
        if last!=t:budget=balance*.1;last=t
        def fill(price,direction):
            p=price*(1+direction*bps/10000)/tick
            return tick*(math.ceil(p-1e-8) if direction==1 else math.floor(p+1e-8))
        entry=fill(o,side);exit=fill(c,-side)
        contracts=lot*math.floor(budget/(entry*cv*lot))
        if contracts<minimum or contracts>maximum:continue
        units=contracts*cv
        gross=side*(c-o)*units
        fee=.0005*(entry+exit)*units
        funding=side*fr*units
        slip=gross-side*(exit-entry)*units
        net=gross-fee-slip-funding
        balance+=net
        rows.append([t,s,side,contracts,entry,exit,gross,fee,slip,funding,n,proxy,net])
    y=pd.DataFrame(rows,columns='exit_kst symbol direction contracts entry_price exit_price gross fee slippage_tick funding events proxy net'.split())
    y.to_csv(r/f'trades{k}_{stack}_{bps}.csv',index=False)
    pnl=y.groupby('exit_kst').net.sum()
    eq=10000+pnl.cumsum()
    dd=100*(1-eq/eq.cummax().clip(lower=10000))
    eq.rename('equity').to_csv(r/f'equity{k}_{stack}_{bps}.csv')
    summary.append([k,stack,bps,len(y),balance,balance/100-100,dd.max(),100*(y.net>0).mean(),y.gross.sum(),y.fee.sum(),y.slippage_tick.sum(),y.funding.sum(),y.events.sum(),y.proxy.sum(),len(f)-len(y)])
    for year,g in pnl.groupby(pnl.index.year):
        start=10000+pnl[pnl.index<g.index.min()].sum()
        annual.append([k,stack,bps,year,100*g.sum()/start])
summary=[];annual=[]
for k in (20,15):
 for stack in (True,False):evaluate(k,stack)
df=pd.DataFrame(summary,columns='k stack bps trades balance return_pct mdd_pct win_pct gross fees slip_ticks funding events proxy skipped'.split())
df.to_csv(r/'summary.csv',index=False)
pd.DataFrame(annual,columns='k stack bps year return_pct'.split()).to_csv(r/'annual.csv',index=False)
print(df[df.bps==5].round(3).to_string(index=False))
