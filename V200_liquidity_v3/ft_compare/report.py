import pandas as pd,numpy as np
from pathlib import Path
r=Path(__file__).parent
orig=pd.read_csv(r.parent/'summary.csv')
rows=[]
for k in (20,15):
 q=pd.read_csv(r/f'q{k}.csv',parse_dates=['exit'])
 q['entry']=q.exit-pd.Timedelta(hours=4)
 q['is_short']=q.ensemble<0
 q['gross']=np.sign(q.ensemble)*q.target
 for stack in (False,True):
    f=pd.read_csv(r/f'fills{k}_{stack}.csv')
    f['symbol']=f.pair.str.split('/').str[0]
    for a,b in [('entry','open_date'),('exit','close_date')]:
        f[a]=pd.to_datetime(f[b],utc=True).dt.tz_localize(None)
    m=q.merge(f,on=['symbol','entry','exit','is_short'],how='outer',indicator=True,validate='1:1')
    print(k,stack,m._merge.value_counts().to_dict(),(m.gross-m.profit_ratio).abs().max())
    m.drop(columns='orders').to_csv(r/f'audit{k}_{stack}.csv',index=False)
    assert not (m._merge=='right_only').any()
    if stack:assert len(q)==len(f)
    for cost in (.3,.5):
        s=(.1*(f.profit_ratio-cost/100)).groupby(f.exit).sum()
        for period,a in [('all',s),('jul_oct',s[s.index<'2026-11-01']),('nov_dec',s[s.index>='2026-11-01'])]:
            eq=(1+a).cumprod()
            o=orig[(orig.name.eq({20:'w42_k20_t0.006_agree0',15:'w42_k15_t0.008_agree0'}[k]))&orig.name.str.endswith('agree0')&(orig.cost_pct==cost)&(orig.period==period)].iloc[0]
            rows.append([k,stack,cost,period,o.trades,f.exit.isin(a.index).sum(),o.return_pct,100*(eq.iloc[-1]-1),o.mdd_pct,100*(1-eq/eq.cummax().clip(lower=1)).max()])
df=pd.DataFrame(rows,columns='k stack cost period original_n ft_n original_pct ft_pct original_mdd ft_mdd'.split())
z=df[df['stack']]
assert (z.original_n==z.ft_n).all() and (z.original_pct-z.ft_pct).abs().max()<1e-7 and (z.original_mdd-z.ft_mdd).abs().max()<1e-7
df.to_csv(r/'comparison.csv',index=False)
print(df[df.period!='jul_oct'].round(4).to_string(index=False))
