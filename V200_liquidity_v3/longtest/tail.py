import requests,pandas as pd
from pathlib import Path
r=Path(__file__).parent
a=pd.read_csv(r/'rates.csv',parse_dates=['time'])
q=pd.read_csv(r/'q20.csv',parse_dates=['exit'])
for s in q.loc[q.exit>='2027-01-01','symbol'].unique():
 data=requests.get(f'https://www.okx.com/api/v5/public/funding-rate-history?instId={s}-USDT-SWAP&limit=100').json()['data']
 for x in data:
    t=pd.Timestamp(int(x['fundingTime']),unit='ms')
    if pd.Timestamp('2026-12-31 16:00')<=t<=pd.Timestamp('2026-12-31 19:00'):a.loc[len(a)]=[s,float(x['realizedRate']),t]
a.drop_duplicates(['symbol','time']).sort_values(['symbol','time']).to_csv(r/'rates.csv',index=False)
