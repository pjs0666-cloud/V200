import pandas as pd,json
from pathlib import Path
r=Path(__file__).parent
prices=json.loads((r/'kst.txt').read_text().split('const PRICES=')[1])
ref=json.JSONDecoder().raw_decode((Path.home()/'Downloads/OKX_AI_Trading_Dashboard_V4.html').read_text(encoding='utf8').split('const PRICES=')[1])[0]
rows=[]
for s,item in prices.items():
 def frame(it):
    f=pd.DataFrame(it['4h'],columns=['time','open','high','low','close','volume','extra'])
    f.time=pd.to_datetime(f.time)
    return f.set_index('time')
 f=frame(item)
 b=frame(ref[s])
 common=f.index.intersection(b.index)
 match=(f.loc[common].open==b.loc[common].open).sum()
 rows.append([s,f.index.min(),f.index.max(),len(f),len(common),match,(f.index.to_series().diff()>pd.Timedelta(hours=4)).sum()])
df=pd.DataFrame(rows,columns='symbol first last candles overlapping matching_open gaps'.split())
df.to_csv(r/'audit.csv',index=False)
print(df[['candles','overlapping','matching_open','gaps']].sum())
print(df[df.gaps>0].head())
