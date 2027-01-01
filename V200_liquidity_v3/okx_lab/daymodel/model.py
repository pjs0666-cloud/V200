from pathlib import Path
from datetime import date,timedelta
import csv,json,math,sys
import numpy as np
import pyarrow.feather as ft
R=Path(__file__).resolve().parent
DATA=Path.home()/'OKX_V160/user_data/data/okx/futures'
H=3600000
T=1672531200000
ORIGIN=date(2023,1,1)
END=date(2026,12,1)
SPLITS=[('dev',date(2023,1,9),date(2024,1,1)),('selection',date(2024,1,1),date(2025,7,1)),('evaluation',date(2025,7,1),END)]
NAMES=['fade','bounce','both','hedge']
def check(ok,label):
    if not ok:raise ValueError(label)
def write(name,rows):
    with (R/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def index(d): return (d-ORIGIN).days*24
def load():
    spec={x['instId']:x for x in json.loads((R.parent/'public.json').read_text())['data']['instruments?instType=SWAP']}
    out={}
    for p in sorted(DATA.glob('*_USDT_USDT-1h-futures.feather')):
        s=p.name.split('_')[0]
        m=spec.get(s+'-USDT-SWAP')
        if not m or m['state']!='live' or m['ctValCcy']!=s or m['ctType']!='linear' or m['ctMult']!='1':continue
        def read(k):
            a=ft.read_table(DATA/(s+'_USDT_USDT-1h-'+k+'.feather'))
            t=a[0].cast('int64').to_numpy()
            check(np.all(t%H==0) and np.all(np.diff(t)>0),s)
            ts=(t-T)//H
            if k=='funding_rate':
                return dict(zip(ts.tolist(),a[1].to_pylist()))
            check(np.all(np.diff(ts)==1),s+' gaps')
            v=np.column_stack([a[x].to_numpy() for x in ('open','high','low','close')])
            check(np.isfinite(v).all() and (v>0).all() and np.all(v[:,1]>=v[:,[0,3]].max(1)) and np.all(v[:,2]<=v[:,[0,3]].min(1)),s)
            if k=='futures':v=np.column_stack([v,a['volume'].to_numpy()])
            return int(ts[0]),v
        j,x=read('futures')
        k,y=read('mark')
        f=read('funding_rate')
        check(min(j+len(x),k+len(y))>=index(END) and len(f)>0,s)
        meta=tuple(float(m[a]) for a in ('ctVal','lotSz','minSz','tickSz','maxMktSz'))
        check(all(z>0 for z in meta),s)
        out[s]=(j,x,k,y,f,min(f),meta,int(m['listTime']))
    return out

def signals(data):
    result={}
    for s,(start,x,k,_,_,_,_,listed) in data.items():
        if s=='BTC':continue
        closes=x[:,3]
        change=closes[23:]/x[:-23,0]-1
        candidates=np.flatnonzero((abs(change)>=.08)&(change*(closes[23:]-x[23:,0])<0))+23
        for i in candidates:
            t=start+i
            if i<168 or t%24>12 or t<k or T+t*H<listed+168*H:continue
            w=x[i-23:i+1]
            if not np.all(w[:,4]>0) or np.dot(w[:,3],w[:,4])<5000000:continue
            r=float(change[i-23])
            vol=float(np.std(closes[i-23:i+1]/closes[i-24:i]-1))
            result.setdefault(t,[]).append((s,r,vol,float(np.min(w[:,3]*w[:,4]))))
    return result

def choose(events,day,name):
    for h in range(13):
        t=index(day)+h
        picks=[z for z in events.get(t,[]) if name=='both' or ((z[1]<0)==(name=='bounce'))]
        if picks:return t,sorted(picks,key=lambda z:(-abs(z[1]),z[0]))[:2]
    return None,[]

def px(mid,d,tick,slip):
    return (math.ceil if d>0 else math.floor)(mid*(1+math.copysign(slip,d))/tick)*tick

def enter(data,picks,t,base,name,slip):
    orders={}
    def add(s,d,value):
        if name=='online':
            value=min(value,.05*base)
        j,x,_,_,_,_,(ct,lot,mn,tick,mx),_=data[s]
        mid=x[t+1-j,3]
        p=px(mid,d,tick,slip)
        n=math.floor(min(mx,value/p/ct)/lot)*lot
        if n>=mn:
            orders[s]=(d*n*ct,p,mid)
    for s,r,v,liq in picks:
        value=min(base*(.075 if name=='hedge' else .15),base*.0025/max(.001,v),liq*.002)
        add(s,1 if r<0 else -1,value)
    if orders and name=='hedge':
        add('BTC',1,sum(abs(q*p) for q,p,_ in orders.values()))
        if 'BTC' not in orders:return {}
    check(sum(abs(q*p) for q,p,_ in orders.values())<=base*.600001,'gross')
    check(all(abs(q*p)<=base*.150001 for q,p,_ in orders.values()),'cap')
    return orders

def simulate(data,events,name,begin,end,slip=.0005,decisions=None):
    cash=peak=10000.
    dd=0
    days=[]
    fills=[]
    d=begin
    stopped=False
    while d<end:
        base=cash
        t,picks=choose(events,d,name) if decisions is None else decisions[d]
        pos=enter(data,picks,t,base,name,slip) if picks else {}
        if pos:
            entry_fee=sum(abs(q*p)*.0005 for q,p,_ in pos.values())
            funding=dict.fromkeys(pos,0.)
            assumed=dict.fromkeys(pos,0)
            actual=dict.fromkeys(pos,0)
            mark=base-entry_fee+sum(q*(mid-p) for q,p,mid in pos.values())
            peak=max(peak,mark)
            dd=max(dd,1-mark/peak)
            for h in range(t+2,t+10):
                mark=worst=base-entry_fee
                exposure=0.
                for s,(q,p,mid) in pos.items():
                    j,x,k,y,f,first,meta,_=data[s]
                    o,hi,lo,c=y[h-k]
                    # Flat immediately before entry and immediately after final bar.
                    if h>t+2:
                        if h in f:
                            check(abs(f[h])<.1,'funding')
                            funding[s]+=q*o*f[h]
                            actual[s]+=1
                        elif h<first and h%4==0:
                            funding[s]+=abs(q)*o*.0001
                            assumed[s]+=1
                    mark+=q*(c-p)-funding[s]
                    worst+=q*((lo if q>0 else hi)-p)-funding[s]-abs(q)*(hi*(slip+.0005)+meta[3])
                    exposure+=abs(q)*hi
                risk=worst<=max(.98*base,.88*peak,.011*exposure) or exposure>1.45*worst
                if risk or h==t+9:
                    for s,(q,p,mid) in pos.items():
                        j,x,k,y,f,first,meta,_=data[s]
                        ref=x[h-j,3]
                        if risk:ref=min(ref,y[h-k,2]) if q>0 else max(ref,y[h-k,1])
                        out=px(ref,-q,meta[3],slip)
                        gross=q*(ref-mid)
                        friction=q*((p-mid)+(ref-out))
                        fee=abs(q)*(p+out)*.0005
                        net=gross-friction-fee-funding[s]
                        cash+=net
                        fills.append(dict(day=str(d),strategy=name,symbol=s,signal_end=t%24+1,entry_hour=t%24+2,exit_hour=h%24+1,
                         qty=q,entry=p,exit=out,gross=gross,slip_ticks=friction,fees=fee,funding=funding[s],estimated=assumed[s],observed=actual[s],net=net,risk=risk))
                    stopped=worst<=max(.88*peak,.011*exposure) or cash<=.88*peak
                    break
                peak=max(peak,mark)
                dd=max(dd,1-mark/peak)
        peak=max(peak,cash)
        dd=max(dd,1-cash/peak)
        days.append(dict(day=str(d),strategy=name,net=cash-base,equity=cash,ret=cash/base-1,dd=dd,trades=len(pos),stopped=stopped))
        if stopped:break
        d+=timedelta(days=1)
    months=[]
    for m in sorted(set(x['day'][:7] for x in days)):
        a=[x for x in days if x['day'][:7]==m]
        months.append(dict(month=m,strategy=name,net=sum(x['net'] for x in a),entry_days=sum(x['trades']>0 for x in a),days=len(a)))
    costs={key:sum(x[key] for x in fills) for key in ('gross','slip_ticks','fees','funding','net')}
    check(abs(costs['net']-cash+10000)<1e-5,'reconcile')
    result=dict(strategy=name,**costs,mdd=dd,roundtrips=len(fills),active=sum(x['trades']>0 for x in days),
                positive_months=sum(x['net']>0 for x in months),months=len(months),stopped=stopped,last=days[-1]['day'])
    return result,months,days,fills

def main():
    data=load()
    events=signals(data)
    summary=[];months=[];days=[];trades=[]
    for period,a,b in SPLITS:
        for slip in [.0005,.001]:
            for name in NAMES:
                r,m,d,f=simulate(data,events,name,a,b,slip)
                summary.append(dict(period=period,bp=round(slip*10000),**r))
                if slip==.0005:
                    for output,items in [(months,m),(days,d),(trades,f)]:
                        output.extend(dict(period=period,**x) for x in items)
                print(period,slip,name,round(r['net'],2),round(r['mdd']*100,2),r['active'],r['positive_months'],r['months'],r['stopped'])
        if period=='selection':
            elig=[x for x in summary if x['period']==period and x['bp']==5 and x['active']>=40]
            pick=max(elig,key=lambda x:(x['positive_months'],x['net']))['strategy'] if elig else 'NONE'
            write('selection.csv',[dict(selected=pick)])
    selected=[x for x in summary if x['period']!='dev' and x['strategy']==pick]
    passed=len(selected)==4 and all(x['net']>0 and x['positive_months']*2>x['months'] and not x['stopped'] for x in selected)
    print('symbols',len(data),'selected',pick,'pass',passed)
    write('decision.csv',[dict(selected=pick,pass_all=passed,live=False)])
    for file,rows in [('summary',summary),('months',months),('days',days),('trades',trades)]:write(file+'.csv',rows)
if __name__=='__main__':
    check(sys.argv[1:]==['backtest'],'offline only')
    main()
