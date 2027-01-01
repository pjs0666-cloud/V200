import requests,io,zipfile,concurrent.futures as cf,pandas as pd,time
from pathlib import Path
R=Path(__file__).parent
D=R/'fund'
D.mkdir(exist_ok=True)
def get(d):
 p=D/(str(d.date())+'.csv')
 if p.exists():return
 for i in range(3):
  try:
   u=f'https://static.okx.com/cdn/okex/traderecords/swaprates/daily/{d:%Y%m%d}/allswap-fundingrates-{d:%Y-%m-%d}.zip?v=1001'
   z=zipfile.ZipFile(io.BytesIO(requests.get(u,timeout=10).content))
   p.write_bytes(z.read(z.namelist()[0]))
   return
  except Exception:time.sleep(1)
 print(d,flush=True)
with cf.ThreadPoolExecutor(8) as pool:list(pool.map(get,pd.date_range('2022-03-01','2026-12-31')))
