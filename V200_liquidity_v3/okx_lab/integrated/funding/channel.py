import sys,pathlib,csv,json,math
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT))
from multi import D,stamp,T,H,date,ft,np,require,contracts
cfg={'BTC':(50,1.25),'ETH':(60,2.)}
def indicators(a,n,k):
    signals={}
    closes=[]
    previous=None
    ema=atr=0
    for i in range(0,len(a)-3,4):
        w=a[i:i+4]
        c=float(w[-1,3])
        hi,lo=float(max(w[:,1])),float(min(w[:,2]))
        prev=closes[-1] if closes else c
        tr=max(hi,prev)-min(lo,prev)
        ema=ema+2*(c-ema)/(n+1) if i else c
        atr=atr+(tr-atr)/n if i else tr
        closes.append(c)
        gap=c-ema-k*atr
        if len(closes)>=600:
            signals[i+4]=(previous<=0<gap and c>sum(closes[-600:])/600,c<ema)
        previous=gap
    return signals

def load():
    result={}
    for s,(n,k) in cfg.items():
        def read(kind):
            a=ft.read_table(D/(s+'_USDT_USDT-1h-'+kind+'.feather'))
            t=a[0].cast('int64').to_numpy()
            if kind=='funding_rate':
                require(np.all(np.diff(t)==8*H),'funding')
                return dict(zip(t,a[1].to_pylist()))
            require(t[0]==T and np.all(np.diff(t)==H),'gap')
            p=np.column_stack([a[col].to_numpy() for col in ('open','high','low','close')])
            require(np.all(np.isfinite(p)&(p>0)),'price')
            return p
        x=read('futures')
        signals=indicators(x,n,k)
        for cut in [9000,17544,24000]:
            require(indicators(x[:cut],n,k)=={i:y for i,y in signals.items() if i<=cut},'leak')
        result[s]=(x,read('mark'),read('funding_rate'),signals)
    return result

def simulate(data,spec,label,start,end,observe=None,rates=None):
    cash=peak=10000.
    dd=fees=funding=0.
    fills=opens=0
    stop=''
    q=dict.fromkeys(cfg,0.)
    active=dict.fromkeys(cfg,False)
    records=[]
    def equity(p):
        return cash+sum(q[s]*p[s] for s in cfg)
    def trade(s,target,p):
        nonlocal cash,fees,fills,opens
        delta=target-q[s]
        if abs(delta)<1e-10:
            return
        ct,lot,mn,tick,mx=spec[s]
        if abs(delta)/ct<mn-1e-8:
            return
        require(abs(delta)/ct<=mx,'market size')
        px=(math.ceil if delta>0 else math.floor)(p*(1+math.copysign(.0003,delta))/tick)*tick
        fee=abs(delta)*px*.0005
        cash-=delta*px+fee
        fees+=fee
        fills+=1
        opens+=int(not q[s] and target>0)
        q[s]=target
    last=stamp(end)
    for t in range(stamp(start),last,H):
        i=(t-T)//H
        if t%(24*H)==0:
            base=records[-1][1] if records else 10000.
            locked=False
            count=fills
        if not stop:
            op={s:data[s][0][i,0] for s in cfg}
            low={s:data[s][1][i,2] for s in cfg}
            close={s:data[s][1][i,3] for s in cfg}
            if t%(8*H)==0:
                for s in cfg:
                    rate=data[s][2][t] if t>=stamp(date(2026,9,23)) else .0001
                    if rates is not None and (s,t) in rates:
                        rate=rates[s,t]
                    require(abs(rate)<.1,'funding rate')
                    cost=q[s]*data[s][1][i,0]*rate
                    if observe and q[s]:
                        observe(label,'KC',s,t,q[s]*data[s][1][i,0],rate)
                    funding+=cost
                    cash-=cost
            if i%4==0 and not locked:
                eq=equity(op)
                for s in cfg:
                    enter,leave=data[s][3][i]
                    active[s]=enter or (active[s] and not leave)
                    ct,lot,mn,_,_=spec[s]
                    sz=math.floor(.5*eq/op[s]/ct/lot)*lot if active[s] else 0
                    trade(s,ct*sz if sz>=mn else 0,op[s])
            worst=equity(low)-sum(q[s]*(low[s]*.0008+spec[s][3]) for s in cfg)
            margin=.011*sum(q[s]*low[s] for s in cfg)
            if worst<=max(.97*base,.88*peak,margin):
                locked=True
                for s in cfg:
                    active[s]=False
                    trade(s,0,min(low[s],data[s][0][i,2]))
                if min(worst,cash)<=max(.88*peak,margin):
                    stop=str(np.datetime64(t,'ms'))[:10]
            if t+H==last:
                for s in cfg:
                    trade(s,0,data[s][0][i,3])
            mark=equity(close)
            require(math.isfinite(mark) and mark>0,'equity')
            peak=max(mark,peak)
            dd=max(dd,1-mark/peak)
        if (t+H)%(24*H)==0:
            records.append([str(np.datetime64(t,'ms'))[:10],mark,mark/base-1,int(mark>=base*1.05),fills-count,dd])
    require(not any(q.values()),'unclosed')
    with (ROOT/(('mixed_' if rates is not None else 'control_')+'kc_'+label+'.csv')).open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow('date equity ret hit fills running_mdd'.split())
        w.writerows(records)
    monthly={}
    for r in records:
        month=r[0][:7]
        monthly[month]=monthly.get(month,0)+r[3]
    return [label,cash-10000,dd,opens,fills,fees,funding,sum(monthly.values()),sum(v>=15 for v in monthly.values()),stop],monthly

if __name__=='__main__':
    data=load()
    spec=contracts(json.loads((ROOT.parents[1]/'public.json').read_text())['data']['instruments?instType=SWAP'])
    with (ROOT/'kc_summary.csv').open('w',newline='') as f,(ROOT/'kc_monthly.csv').open('w',newline='') as g:
        w,v=csv.writer(f),csv.writer(g)
        w.writerow('period net mdd roundtrips fills fees funding hits passed_months stop'.split())
        v.writerow(['period','month','hits'])
        for label,start,end in [('dev',date(2023,5,1),date(2024,1,1)),('selection',date(2024,1,1),date(2025,1,1)),('evaluation',date(2025,1,1),date(2026,12,1))]:
            row,m=simulate(data,spec,label,start,end)
            w.writerow(row)
            v.writerows((label,k,h) for k,h in m.items())
            print(row)
