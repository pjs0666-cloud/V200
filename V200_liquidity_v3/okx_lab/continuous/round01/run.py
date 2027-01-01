import sys,pathlib
HERE=pathlib.Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[1]/'pair58'))
import study as pair
from study import *

def refs(data):
    ref={}
    for s in data:
        a=ft.read_table(DATA/(s+'_USDT_USDT-5m-futures.feather'),columns=['date','close'])
        t=a[0].cast('int64').to_numpy()
        c=a[1].to_numpy()
        idx=np.flatnonzero((t-T)%H==3000000)
        for i in idx:
            u=int((t[i]-T)//H)
            if u%24 in (2,14):
                check(t[i]+300000==T+(u+1)*H-300000,'time')
                ref[u,s]=float(c[i])
    return ref

def orders(data,candidates,t,cash,slip,ref):
    p={}
    for e,s,d,v,reg in candidates:
        j,x,_,_,_,_,spec,_=data[s]
        ct,lot,mn,tick,mx,limit,amt=spec
        pre=ref[t,s]
        check(math.isfinite(pre) and pre>0,'pre')
        low=min(x[t-j-4:t-j,3]*x[t-j-4:t-j,4])
        budget=min(cash*.1,cash*.0015/max(.001,v),low*.001,amt)
        price=px(pre,d,tick,slip)
        size=math.floor(min(mx,limit,budget/(pre*1.02+tick)/ct)/lot)*lot
        if size<mn or abs(price/pre-1)>.005:return {}
        p[s]=dict(q=d*size*ct,entry=price,mid=pre,expected=e,regime=reg,funding=0.,observed=0,estimated=0)
    if not p:return {}
    a,b=[z['entry']*z['q'] for z in p.values()]
    return p if a*b<0 and abs(a+b)<=.05*max(abs(a),abs(b)) else {}

def fill(data,candidates,t,cash,slip):
    p=orders(data,candidates,t,cash,slip,prices)
    for s,z in p.items():
        j,x,_,_,_,_,spec,_=data[s]
        mid=x[t-j,3]
        z.update(mid=mid,entry=px(mid,z['q'],spec[3],slip))
        check(abs(z['q']*z['entry'])<=cash*.1,'cap breached, halt')
    return p

def fault(a,b,fa,fb):
    check(0<=fa<=1 and 0<=fb<=1,'fraction')
    x=a['qty']*a['entry_px']*fa
    y=b['qty']*b['entry_px']*fb
    return dict(long_fill=fa,short_fill=fb,gross_open=abs(x)+abs(y),net_open=x+y,
        halt=fa!=1 or fb!=1,closed=False)

def main():
    global prices
    data=load();prices=refs(data)
    summary=[];months=[];trades=[];failure=[]
    orig=pair.fit
    engine.open_trades=fill;engine.select=choose
    try:
        for name in ['prior','defensive']:
            target=HERE/name;target.mkdir()
            pair.OUT=target
            if name=='defensive':
                pair.fit=lambda x,y:orig(x,np.clip(y,-.02,.02))
            pred=pair.fit_pairs(data)
            if name=='defensive':
                pred={t:{s:z for s,z in g.items() if z[2]<.01} for t,g in pred.items()}
            for period,start,end in PERIODS[1:]:
                for stress in (False,True):
                    r,days,m,l=simulate(data,(pred,{}),'pair',start,end,stress)
                    for dest,items in [(summary,[r]),(months,m),(trades,l)]:
                        dest.extend(dict(model=name,period=period,stress=stress,**x) for x in items)
                    for a,b in zip(l[::2],l[1::2],strict=True):
                        check(a['day']==b['day'] and a['h']==b['h'] and a['qty']>0>b['qty'],'legs')
                        for f,g in [(1,0),(0,1),(1,.5),(.5,1)]:
                            event=fault(a,b,f,g)
                            check(event['halt'] and not event['closed'] and event['gross_open']>0,'unresolved')
                            failure.append(dict(model=name,period=period,stress=stress,day=a['day'],h=a['h'],long=a['symbol'],short=b['symbol'],**event))
                    print(name,period,stress,r['net'],r['trades'],r['mdd'],r['last'])
    finally:
        engine.open_trades=open_trades;engine.select=select;pair.fit=orig
    pair.OUT=HERE
    for k,v in [('summary',summary),('monthly',months),('trades',trades),('faults',failure)]:
        out(k,v)
    out('decision',[dict(approved=False,independent=False,realtime=False)])
if __name__=='__main__':
    check(sys.argv[1:]==['offline'],'offline only')
    with threadpool_limits(limits=1):main()
