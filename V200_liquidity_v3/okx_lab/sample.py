import csv, http.client, json, time
from pathlib import Path
for s in 'BTC ETH SOL XRP DOGE ADA'.split():
    name=s+'-USDT-SWAP'
    c=http.client.HTTPSConnection('www.okx.com',timeout=15)
    c.request('GET','/api/v5/market/history-candles?instId='+name+'&bar=5m&after=1797408300000&limit=100')
    rows=json.loads(c.getresponse().read())['data']
    c.close()
    with (Path('../market_data')/(name+'_5m.csv')).open() as f:
        a={r[0]:r for r in csv.reader(f)}
    print(name,len(rows),sum(list(map(float,r))==list(map(float,a[r[0]])) for r in rows),min(r[0] for r in rows),max(r[0] for r in rows))
    time.sleep(.5)
