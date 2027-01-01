import pandas as pd,requests,time,json
from pathlib import Path
R=Path(__file__).parent
D=Path.home()/'OKX_V160/user_data/data/okx/futures'
a=requests.get('https://www.okx.com/api/v5/public/instruments?instType=SWAP').json()['data']
(R/'spec.json').write_text(json.dumps(a))
out={}
session=requests.Session()
for path in sorted(D.glob('*-1h-futures.feather')):
 s=path.name.split('_')[0]
 f=pd.read_feather(path).set_index('date').tz_localize(None)
 g=f.resample('4h').agg(dict(open='first',high='max',low='min',close='last',volume='sum'))
 g=g[f.resample('4h').size()==4]
 rows=[]
 for end,start in [('2027-01-01','2026-12-24'),('2023-01-01','2021-11-01')]:
  if end=='2023-01-01' and g.index.min()>pd.Timestamp('2023-01-02'):continue
  t=pd.Timestamp(end).value//10**6
  while t>pd.Timestamp(start).value//10**6:
   time.sleep(.115)
   for retry in range(4):
    try:
     v=session.get(f'https://www.okx.com/api/v5/market/history-candles?instId={s}-USDT-SWAP&bar=4H&after={t}&limit=300',timeout=12).json()['data']
     break
    except Exception:time.sleep(1)
   else:raise RuntimeError(s)
   if not v:break
   rows.extend([[str(pd.Timestamp(int(z[0]),unit='ms')),*map(float,z[1:5]),float(z[6]),0] for z in v if z[8]=='1' and (end=='2023-01-01' or int(z[0])>=pd.Timestamp('2026-12-24').value//10**6)])
   t=int(v[-1][0])
   if len(v)<300:break
 out[s]={'4h':rows+[[str(x),*y,0] for x,*y in g.itertuples(name=None) if x<pd.Timestamp('2026-12-24')]}
 print(s,len(out[s]['4h']),flush=True)
(R/'bars.txt').write_text('const PRICES='+json.dumps(out))
