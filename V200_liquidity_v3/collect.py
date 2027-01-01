"""Public market data only. No keys, accounts or orders."""
import argparse,csv,json,time,urllib.parse,urllib.request,datetime
from pathlib import Path
ROOT='https://www.okx.com'
PINNED='BTC ETH SOL DOGE XRP PEPE SHIB SUI HYPE ZEC ADA LINK AVAX NEAR AAVE'.split()
FIELDS=['ts','open','high','low','close','contracts','base_volume','quote_volume_usdt','confirm']

def get(path,params):
    url=ROOT+path+'?'+urllib.parse.urlencode(params)
    for i in range(4):
        try:
            time.sleep(.22)
            req=urllib.request.Request(url,headers={'User-Agent':'V200-research/1.0'})
            with urllib.request.urlopen(req,timeout=20) as r: obj=json.load(r)
            if obj.get('code')!='0':raise RuntimeError(str(obj.get('code'))+': '+str(obj.get('msg')))
            return obj['data']
        except Exception:
            if i==3:raise
            time.sleep(2**i)

def universe(tickers,instruments,n):
    active={x['instId'] for x in instruments if x.get('state')=='live' and x.get('settleCcy')=='USDT' and x['instId'].endswith('-USDT-SWAP')}
    scores=[]
    for x in tickers:
        if x['instId'] not in active:continue
        try: score=float(x['last'])*float(x['volCcy24h'])
        except (KeyError,ValueError):continue
        if score>0:scores.append((score,x['instId']))
    ranked=[s for _,s in sorted(scores,reverse=True)]; pins=[x+'-USDT-SWAP' for x in PINNED if x+'-USDT-SWAP' in active]
    return list(dict.fromkeys(pins+ranked))[:n]

def collect(symbol,bar,start,end,fetch=get):
    cursor=end;rows={}
    while cursor>start:
        batch=fetch('/api/v5/market/history-candles',{'instId':symbol,'bar':bar,'after':str(cursor),'limit':'100'})
        if not batch:break
        oldest=min(int(x[0]) for x in batch)
        if oldest>=cursor:raise RuntimeError('pagination did not advance')
        for row in batch:
            t=int(row[0]);
            if len(row)==9 and row[8]=='1' and start<=t<end:rows[t]=row
        cursor=oldest
    return [rows[t] for t in sorted(rows)]

def audit(rows,start,end,step):
    first=((start+step-1)//step)*step; expected=max(0,(end-1-first)//step+1); actual={int(x[0]) for x in rows if first<=int(x[0])<end and int(x[0])%step==0}
    return expected,len(actual),expected-len(actual)

def save(path,fields,rows):
    tmp=path.with_suffix('.tmp');
    with tmp.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(fields);w.writerows(rows)
    tmp.replace(path)

def main():
    p=argparse.ArgumentParser();p.add_argument('--top',type=int,default=100);p.add_argument('--days',type=int,default=30);p.add_argument('--bar',choices=['1m','5m'],default='5m');p.add_argument('--out',default='market_data');a=p.parse_args()
    if not 1<=a.top<=150 or not 1<=a.days<=365:p.error('top 1..150, days 1..365')
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True);step=int(a.bar[:-1])*60000;end=int(time.time()*1000)//step*step;start=end-a.days*86400000
    symbols=universe(get('/api/v5/market/tickers',{'instType':'SWAP'}),get('/api/v5/public/instruments',{'instType':'SWAP'}),a.top)
    if not symbols:raise RuntimeError('No active USDT swaps found')
    manifest={'snapshot_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'symbols':symbols,'start_ms':start,'end_ms':end,'bar':a.bar,'universe_note':'Present-day liquidity proxy plus pinned active coins; survivorship bias in historical tests. Candle quote_volume_usdt is official.'}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8');report=[]
    for sym in symbols:
        try:
            rows=collect(sym,a.bar,start,end);save(out/(sym+'_'+a.bar+'.csv'),FIELDS,rows);n,k,missing=audit(rows,start,end,step);report.append([sym,n,k,missing,'ok' if missing==0 else 'incomplete',''])
        except Exception as e:report.append([sym,'','','','error',str(e)])
        save(out/'audit.csv',['symbol','expected','valid','missing','status','error'],report);print(report[-1],flush=True)
if __name__=='__main__':main()
