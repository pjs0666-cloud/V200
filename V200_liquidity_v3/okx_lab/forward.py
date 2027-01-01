import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from engine import *
import time,http.client,sqlite3
from contextlib import closing

def get(path):
    with closing(http.client.HTTPSConnection('www.okx.com',timeout=12)) as c:
        c.request('GET','/api/v5/'+path)
        r=c.getresponse()
        require(r.status==200,'HTTP '+str(r.status))
        x=json.loads(r.read())
        require(x.get('code')=='0' and isinstance(x.get('data'),list) and x['data'],'OKX payload')
        return x['data']

def now():
    return int(get('public/time')[0]['ts'])

def rows(path,n,t):
    a={}
    for row in get(path):
        if row[-1]!='1':
            continue
        k=int(row[0])
        require(k not in a,'duplicate response')
        a[k]=list(map(float,row[1:5]))
    return [a[t-i*H] for i in reversed(range(n))]

def quote(x,q):
    bid,ask,last=map(float,[x['bidPx'],x['askPx'],x['last']])
    require(0<bid<=ask and ask/bid<=1.003 and bid*.995<=last<=ask*1.005
            and math.isfinite(last),'spread or quote')
    return bid if q>0 else ask if q<0 else last

def snapshot(a):
    ts=now()
    if ts%H<60000:
        time.sleep((60000-ts%H)/1000+1)
        ts=now()
    t=ts-ts%H-H
    if t==a['last']:
        return t,None,None
    require(a['last'] is None or a['last']+H==t,'missed hourly poll')
    spec=contracts(get('public/instruments?instType=SWAP'))
    b={}
    for s in S:
        inst=s+'-USDT-SWAP'
        args='?instId='+inst+'&bar=1H&limit=30'
        candles=rows('market/candles'+args,26,t)
        o,h,l,c=rows('market/mark-price-candles'+args,1,t)[0]
        r=0.
        if t%(8*H)==0 and s in a['pos']:
            f=get('public/funding-rate-history?instId='+inst+'&limit=5')
            r=next(float(z['realizedRate']) for z in f if int(z['fundingTime'])==t)
        b[s]=[[z[3] for z in candles[:-1]],0,l,h,c,o,r]
    prices={z['instId']:z for z in get('market/tickers?instType=SWAP')}
    end=now()
    require(end//H==ts//H,'hour changed')
    if a['pos'] or t//H%24==0:
        require(end%H<300000,'late execution')
    for s in S:
        x=prices[s+'-USDT-SWAP']
        require(0<=end-int(x['ts'])<60000,'stale ticker')
        b[s][1]=quote(x,a['pos'].get(s,[0])[0])
        b[s].extend([float(x['bidPx']),float(x['askPx'])])
    return t,b,spec

def poll(db,fetch=snapshot):
    with closing(sqlite3.connect(db,timeout=60)) as c:
        c.execute('CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY, state TEXT, fills TEXT, error TEXT)')
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT state,error FROM journal ORDER BY id DESC LIMIT 1').fetchone()
        a=json.loads(row[0]) if row else initial()
        require(not row or not row[1],'latched error')
        require(not a['stop'],'risk halt')
        old=json.dumps(a)
        try:
            t,b,spec=fetch(a)
            if t==a['last']:
                c.rollback()
                return 'duplicate'
            logs=step(a,t,b,spec)
            c.execute('INSERT INTO journal(state,fills) VALUES (?,?)',(json.dumps(a,allow_nan=False),json.dumps(logs)))
            c.commit()
            return a
        except Exception as e:
            with c:
                c.execute('INSERT INTO journal(state,fills,error) VALUES (?,?,?)',(old,'[]',type(e).__name__))
            raise

if __name__=='__main__':
    require(sys.argv[1:] in (['once'],['watch'],['probe'],['smoke']),'once/watch/probe/smoke')
    if sys.argv[1]=='probe':
        t,b,m=snapshot(initial())
        print('snapshot',t,{s:x[1] for s,x in b.items()})
    elif sys.argv[1]=='smoke':
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'smoke.sqlite'
            print(poll(db))
            require(poll(db)=='duplicate','repeat')
            print('duplicate ignored')
    else:
        while True:
            state=poll(Path(__file__).with_name('paper.sqlite'))
            print(state,flush=True)
            if sys.argv[1]=='once' or isinstance(state,dict) and state['stop']:
                break
            time.sleep(60)
