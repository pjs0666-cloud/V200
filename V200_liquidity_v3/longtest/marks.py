from pathlib import Path
import requests,pandas as pd,time
r=Path(__file__).parent
rates=pd.read_csv(r/'rates.csv',parse_dates=['time'])
session=requests.Session()
out={}
for k in [20,15]:
 q=pd.read_csv(r/f'q{k}.csv',parse_dates=['exit'])
 for s,g in q.groupby('symbol'):
    times=rates.loc[rates.symbol==s,'time']
    for t in g.exit:
        end=t-pd.Timedelta(hours=9)
        if pd.Timestamp('2023-01-02')<end<pd.Timestamp('2026-12-24'):continue
        for z in times[(times<=end)&(times>end-pd.Timedelta(hours=4))]:
            if (s,z) in out:continue
            for retry in range(3):
                try:
                    time.sleep(.13)
                    data=session.get(f'https://www.okx.com/api/v5/market/history-mark-price-candles?instId={s}-USDT-SWAP&bar=1H&after={z.value//1000000+1}&limit=100',timeout=10).json()['data']
                    for x in data:out[s,pd.Timestamp(int(x[0]),unit='ms')]=float(x[1])
                    break
                except Exception:time.sleep(1)
pd.DataFrame([(s,t,v) for (s,t),v in out.items()],columns=['symbol','time','mark']).to_csv(r/'extra_marks.csv',index=False)
print(len(out))
