import json, http.client, time, datetime

symbols = 'BTC ETH SOL XRP DOGE ADA'.split()
data = {}
for path in ['instruments?instType=SWAP'] + [
        'funding-rate-history?instId='+s+'-USDT-SWAP&limit=400' for s in symbols]:
    c = http.client.HTTPSConnection('www.okx.com', timeout=10)
    c.request('GET', '/api/v5/public/'+path)
    r = c.getresponse()
    payload = json.loads(r.read())
    if r.status != 200 or payload['code'] != '0' or not payload['data']:
        raise ValueError(path)
    data[path] = payload['data']
    c.close()
    time.sleep(.6)
with open('public.json','x') as f:
    json.dump(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),data=data),f)
