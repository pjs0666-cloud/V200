from pathlib import Path
import pandas as pd,numpy as np
from model import load,predictions
root=Path(__file__).parent
f,x=load(root/'kst.txt')
p=predictions(f,x)
f=f.sort_values(['symbol','time'])
f['liq']=(f.close*f.volume).groupby(f.symbol).transform(lambda v:v.rolling(42).median().shift())
p=p.merge(f[['time','symbol','liq']])
p['rank']=p.groupby('time').liq.rank(method='first',ascending=False)
p['score']=p.ensemble.abs()
p['exit']=p.time+pd.Timedelta(hours=8)
p=p[p.exit.between('2022-03-01',f.time.max())]
for k,t in [(15,.008),(20,.006)]:
 q=p[(p['rank']<=k)&(p.score>=t)].sort_values(['time','score','symbol'],ascending=[True,False,True]).groupby('time').head(2)
 print('missing targets',q.target.isna().sum());q=q.dropna(subset=['target'])
 q.to_csv(root/f'q{k}.csv',index=False)
 print(k,len(q),q.symbol.unique(),100*((1+(.1*(np.sign(q.ensemble)*q.target-.003)).groupby(q.exit).sum()).prod()-1))
