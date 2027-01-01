from pathlib import Path
import pandas as pd,numpy as np
r=Path(__file__).parent
cache={}
rows=[]
for k in (20,15):
 for st in (True,False):
    a=pd.read_csv(r/f'trades{k}_{st}_5.csv',parse_dates=['exit_kst'])
    balance=peak=10000
    worst=0;worst_time=None
    for t,g in a.groupby('exit_kst'):
        risk=np.zeros(4)
        for x in g.itertuples():
            if x.symbol not in cache:cache[x.symbol]=pd.read_csv(r/(x.symbol+'.csv'),parse_dates=['date']).set_index('date')
            d=cache[x.symbol].loc[pd.date_range(t-pd.Timedelta(hours=13),periods=4,freq='h')]
            price=d.low if x.direction==1 else d.high
            units=x.fee/(.0005*(x.entry_price+x.exit_price))
            risk+=x.direction*units*(price.values-x.entry_price)-x.fee-max(0,x.funding)
        dd=100*(1-(balance+risk.min())/peak)
        if dd>worst:worst,worst_time=dd,t
        balance+=g.net.sum()
        peak=max(peak,balance)
    assert abs(balance-pd.read_csv(r/f'equity{k}_{st}_5.csv').equity.iloc[-1])<.0001
    rows.append([k,st,worst,worst_time,a.net.max(),a.net.min(),(a.net[a.net>0].sum()/-a.net[a.net<0].sum())])
df=pd.DataFrame(rows,columns=['k','stack','adverse_pct','exit_kst','best','worst','pf'])
print(df)
df.to_csv(r/'risk.csv',index=False)
