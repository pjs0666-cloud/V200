import sys,csv,pathlib,hashlib
from datetime import date,timedelta
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT))
sys.path.append(str(ROOT.parents[1]/'execution'))
import scenario_engine as engine
from scenario_engine import H,S,contracts,step,require,initial,json,math
import pyarrow.feather as ft
import numpy as np
D=pathlib.Path(r'~\OKX_V160\user_data\data\okx\futures').expanduser()
START=date(2023,1,1)
def stamp(d):
    return (d-date(1970,1,1)).days*24*H
T=stamp(START)
names=('BASE','MWF','TREND')
def save(name,rows):
    with (ROOT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def read(write=True):
    universe={}
    trade={}
    stats=[]
    for path in sorted(D.glob('*_USDT_USDT-1h-futures.feather')):
        s=path.name.split('_')[0]
        a=ft.read_table(path)
        t=a[0].cast('int64').to_numpy()
        x=a['close'].to_numpy()
        require(str(a[0].type)=='timestamp[ms, tz=UTC]' and t[0]%H==0 and
                np.all(np.diff(t)==H) and np.all(np.isfinite(x)&(x>0)),s)
        universe[s]=(int((t[0]-T)//H),x)
        stats.append(dict(symbol=s,first=str(a[0][0]),last=str(a[0][-1]),rows=len(t),
                          zero_volume=int((a['volume'].to_numpy()==0).sum())))
        if s in S:
            m=ft.read_table(path.with_name(s+'_USDT_USDT-1h-mark.feather'))
            f=ft.read_table(path.with_name(s+'_USDT_USDT-1h-funding_rate.feather'))
            events=f[0].cast('int64').to_pylist()
            require(t[0]==T and np.array_equal(t,m[0].cast('int64').to_numpy()) and
                    events==list(range(events[0],events[-1]+1,8*H)),s)
            trade[s]=(x.tolist(),*[m[k].to_pylist() for k in ['low','high','close','open']],
                      dict(zip(events,f[1].to_pylist())))
    require(len(universe)==58 and set(trade)==set(S),'coverage')
    if write:
        save('universe.csv',stats)
    return universe,trade

def past(u,i):
    return {s:float(x[i-j-1]/x[i-j-169]-1) for s,(j,x) in u.items() if 169<=i-j<=len(x)}

def allow(name,d,r,order):
    if name=='BASE':
        return True
    if name=='MWF':
        return d.weekday() in (0,2,4)
    n=len(r)
    return (n>=10 and n<=3*sum(v>0 for v in r.values())<=2*n
        and all(s in r and r[s]<0 for s in order[:2])
        and all(s in r and r[s]>0 for s in order[-2:]))

def choose(rows):
    return max((r for r in rows if r['roundtrips']>=40),
               key=lambda r:(r['net'],-r['mdd']),default=None)

def main(u,b,label,observe=None,rates=None):
    spec=contracts(json.loads((ROOT.parents[1]/'public.json').read_text())['data']['instruments?instType=SWAP'])
    summary=[]
    daily=[]
    monthly={}
    breadth=[]
    for period,start,end in [('dev',date(2023,1,3),date(2024,1,1)),
                              ('selection',date(2024,1,1),date(2025,1,1)),
                              ('evaluation',date(2025,1,1),date(2026,12,1))]:
        states={k:initial() for k in names}
        stopped={}
        d=start
        while d<end:
            i=(stamp(d)-T)//H
            r=past(u,i)
            breadth.append(dict(day=d,n=len(r),positive=sum(x>0 for x in r.values())))
            for k,a in states.items():
                before=a['cash']
                fills=a['fills']
                for h in range(24):
                    if a['stop']:
                        break
                    t=stamp(d)+h*H
                    j=i+h
                    bar={}
                    for s,(x,l,hi,c,o,f) in b.items():
                        rate=0.
                        if h%8==0 and s in a['pos']:
                            rate=f[t] if d>=date(2026,9,23) else math.copysign(.0001,a['pos'][s][0])
                            if rates is not None and (s,t) in rates:
                                rate=rates[s,t]
                            if observe:
                                observe(period,k,s,t,a['pos'][s][0]*o[j],rate)
                        bar[s]=(x[i-25:i],x[j],l[j],hi[j],c[j],o[j],rate)
                    step(a,t,bar,spec,lambda order:allow(k,d,r,order))
                    if a['stop']:
                        stopped[k]=str(d)
                require(not a['pos'] and (a['fills']-fills) in (0,8),'position')
                hit=int(a['cash']>=before*1.05)
                trips=(a['fills']-fills)//2
                daily.append(dict(period=period,strategy=k,day=d,equity=a['cash'],ret=a['cash']/before-1,
                                  hit=hit,roundtrips=trips,mdd=a['dd'],halt=a['stop']))
                key=(period,str(d)[:7],k)
                row=monthly.setdefault(key,dict(period=period,month=key[1],strategy=k,net=0.,hits=0,roundtrips=0,days=0))
                row['net']+=a['cash']-before
                row['hits']+=hit
                row['roundtrips']+=trips
                row['days']+=1
            d+=timedelta(days=1)
        for k,a in states.items():
            summary.append(dict(period=period,strategy=k,net=a['cash']-10000,ret=a['cash']/10000-1,
                    mdd=a['dd'],roundtrips=a['fills']//2,fees=a['fees'],funding_cost=a['fund'],
                    hits=sum(x['hits'] for x in monthly.values() if x['strategy']==k and x['period']==period),
                    stop=stopped.get(k,'')))
    if label=='control':
        with (ROOT.parents[1]/'limited'/'summary.csv').open() as f:
            require(list(csv.DictReader(f))==[{k:str(v) for k,v in r.items()} for r in summary],'reference')
    if observe:
        save(label+'_monthly.csv',list(monthly.values()))
        return summary
    save(label+'_summary.csv',summary)
    save(label+'_monthly.csv',list(monthly.values()))
    for row in summary[-3:]:
        print(label,row['strategy'],round(row['net'],2),round(row['mdd']*100,2),row['roundtrips'],row['hits'],row['stop'])
if __name__=='__main__':
    u,b=read()
    for label,engine.slip,engine.delay in [('control',.0003,0),('slip6',.0006,0),('late',.0003,1)]:
        main(u,b,label)
