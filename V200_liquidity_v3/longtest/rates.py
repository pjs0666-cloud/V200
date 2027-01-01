import csv,json,pandas as pd
from pathlib import Path
r=Path(__file__).parent
symbols=set(pd.read_csv(r.parent/'okx_lab/inventory.csv').symbol)
spec={x['instId'].split('-')[0]:x for x in json.loads((r/'spec.json').read_text()) if x['instId'].endswith('-USDT-SWAP')}
print('missing spec',symbols-spec.keys())
rows=[]
for p in sorted((r/'fund').glob('*.csv')):
 for item in csv.reader(p.open(encoding='utf-8-sig')):
    if item and item[1]!="None" and item[0].endswith('-USDT-SWAP') and item[0].split('-')[0] in symbols:
        rows.append((item[0].split('-')[0],float(item[1]),int(item[2])))
a=pd.DataFrame(rows,columns=['symbol','rate','time'])
a.time=pd.to_datetime(a.time,unit='ms').dt.round('h')
a=a.drop_duplicates().sort_values(['symbol','time'])
print(len(a),a.duplicated(['symbol','time']).sum(),a.time.max())
print(a.groupby('symbol').time.diff().value_counts().head(8))
a.to_csv(r/'rates.csv',index=False)
