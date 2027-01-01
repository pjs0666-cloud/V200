from pathlib import Path
import pandas as pd,numpy as np
r=Path(__file__).parent
df=pd.read_csv(r/'summary.csv')
for x in df.itertuples():
 f=pd.read_csv(r/f'trades{x.k}_{x.stack}_{x.bps}.csv')
 assert abs(10000+f.net.sum()-x.balance)<1e-6
 assert np.allclose(f.net,f.gross-f.fee-f.slippage_tick-f.funding)
 assert not f.duplicated(['symbol','exit_kst']).any()
 assert f.groupby('exit_kst').size().max()<=2
 assert (f.contracts>0).all()
print(df[df.bps==5].round(4).to_string(index=False))
print(df[df['stack']].pivot(index='bps',columns='k',values='return_pct').round(3))
print(pd.read_csv(r/'annual.csv').query('stack==True and bps==5').pivot(index='year',columns='k',values='return_pct').round(3))
print(pd.read_csv(r/'risk.csv').round(3))
