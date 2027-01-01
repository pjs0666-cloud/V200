import sys,pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from learn import *
from collections import defaultdict

def forecasts():
    check(hashlib.sha256((ROOT/'forecasts.csv').read_bytes()).hexdigest()==(ROOT/'forecast.sha256').read_text(),'forecast mismatch')
    out=defaultdict(list)
    for x in read('forecasts.csv'):
        out[int(x['hour'])].append((x['symbol'],*[float(x[k]) for k in ['probability','forecast','vol','liquidity']]))
    return out

def choose(data,rows,t):
    sides={1:[],-1:[]}
    for s,p,mu,v,liq in rows:
        j,x,k,y,f,first,spec,listed=data[s]
        if not spec or T+t*H<listed or liq<5e6 or abs(mu)<.0035:continue
        d=1 if mu>0 else -1
        if d*(p-.5)<.01:continue
        cost=.0022+2*spec[3]/x[t-j-1,3]
        if abs(mu)<=cost:continue
        sides[d].append((abs(mu)-cost,s,d,v,p,mu))
    return [z for group in sides.values() for z in sorted(group,reverse=True)[:2]]

def px(x,d,step,slip):
    return (math.ceil if d>0 else math.floor)(x*(1+math.copysign(slip,d))/step)*step

def enter(data,chosen,t,cash,slip):
    pos={}
    for score,s,d,v,p,mu in chosen:
        j,x,k,y,f,first,spec,listed=data[s]
        ct,lot,mn,tick,mx,limit,amt=spec
        mark=x[t-j,3]
        price=px(mark,d,tick,slip)
        liq=min(x[t-j-4:t-j,3]*x[t-j-4:t-j,4])
        budget=min(cash*.10,cash*.0015/max(.001,v),liq*.001,amt)
        sz=math.floor(min(limit,mx,budget/price/ct)/lot)*lot
        if sz<mn or abs(price/mark-1)>.005:continue
        q=d*ct*sz
        pos[s]=dict(q=q,entry=price,ref=mark,prob=p,mu=mu,funding=0.,est=0,obs=0)
    check(len(pos)<=4 and sum(abs(z['q']*z['entry']) for z in pos.values())<=cash*.400001,'gross')
    return pos

def simulate(data,pred,start,end,stress=False):
    cash=peak=10000.
    dd=0.
    slip=.001 if stress else .0005
    daily=[];trades=[];months=[]
    d=start
    halt=False
    while d<end:
        base=cash
        locked=False
        count=len(trades)
        for h in (2,14):
            if locked or halt:break
            t=hour(d)+h
            check(t in pred,'missing predictions')
            pos=enter(data,choose(data,pred[t],t),t,cash,slip)
            if not pos:continue
            entry_fee=sum(abs(a['q'])*a['entry']*.0005 for a in pos.values())
            mark=cash-entry_fee+sum(a['q']*(a['ref']-a['entry']) for a in pos.values())
            peak=max(peak,mark)
            dd=max(dd,1-mark/peak)
            for u in range(t+1,t+9):
                mark=worst=cash-entry_fee
                gross=0.
                for s,a in pos.items():
                    j,x,k,y,f,first,spec,_=data[s]
                    o,high,low,close=y[u-k]
                    q=a['q']
                    if u>t+1:
                        if u in f:
                            a['funding']+=q*o*f[u]
                            a['obs']+=1
                        elif u<first and u%4==0:
                            a['funding']+=abs(q)*o*(.0002 if stress else .0001)
                            a['est']+=1
                    mark+=q*(close-a['entry'])-a['funding']
                    worst+=q*((low if q>0 else high)-a['entry'])-a['funding']-abs(q)*(high*(.0005+slip)+spec[3])
                    gross+=abs(q)*high
                risk=worst<=max(.98*base,.88*peak,.011*gross) or gross>1.45*worst
                if risk or u==t+8:
                    for s,a in pos.items():
                        j,x,k,y,f,first,spec,_=data[s]
                        q=a['q']
                        ref=x[u-j,3]
                        if risk:ref=min(ref,y[u-k,2]) if q>0 else max(ref,y[u-k,1])
                        exit_px=px(ref,-q,spec[3],slip)
                        pre=q*(ref-a['ref'])
                        drag=q*((a['entry']-a['ref'])+(ref-exit_px))
                        fees=abs(q)*(exit_px+a['entry'])*.0005
                        net=pre-drag-fees-a['funding']
                        cash+=net
                        trades.append(dict(day=str(d),signal=h,entry_hour=h+1,exit_hour=u-hour(d)+1,symbol=s,
                            **a,exit=exit_px,gross=pre,slippage=drag,fees=fees,net=net,risk=bool(risk)))
                    mark=cash
                    locked=risk or cash<=.98*base
                    halt=bool(worst<=max(.88*peak,.011*gross) or cash<=.88*peak)
                peak=max(peak,mark)
                dd=max(dd,1-mark/peak)
                if risk:break
        daily.append(dict(day=str(d),net=cash-base,equity=cash,ret=cash/base-1,dd=dd,trades=len(trades)-count,halt=halt))
        if halt:break
        d+=timedelta(days=1)
    for m in sorted({x['day'][:7] for x in daily}):
        a=[x for x in daily if x['day'][:7]==m]
        months.append(dict(month=m,days=len(a),net=sum(x['net'] for x in a),ret=a[-1]['equity']/(a[0]['equity']-a[0]['net'])-1,
                           trades=sum(x['trades'] for x in a),halt=a[-1]['halt']))
    total={k:sum(x[k] for x in trades) for k in ('gross','slippage','fees','funding','net','est','obs')}
    check(abs(total['net']-cash+10000)<1e-6,'journal')
    return dict(**total,ret=cash/10000-1,mdd=dd,trades=len(trades),active=sum(x['trades']>0 for x in daily),
        win_months=sum(x['net']>0 for x in months),months=len(months),mean_monthly=np.mean([x['ret'] for x in months]),
        halt=halt,last=daily[-1]['day']),daily,months,trades

def main():
    data=load();pred=forecasts()
    out=[];days=[];months=[];ledger=[];reset=[]
    for period,start,end in [('development',date(2024,1,1),date(2025,1,1)),('evaluation',date(2025,1,1),date(2026,12,1)),('recent',date(2026,12,1),END)]:
        for stress in [False,True]:
            r,d,m,tx=simulate(data,pred,start,end,stress)
            out.append(dict(period=period,stress=stress,**r))
            for dest,src in [(days,d),(months,m),(ledger,tx)]:
                dest.extend(dict(period=period,stress=stress,**x) for x in src)
            print(period,stress,round(r['net'],2),round(r['mdd']*100,3),r['trades'],r['active'],r['win_months'],r['months'],r['halt'])
    for i in range(23):
        a=date(2025+i//12,1+i%12,1)
        b=date(2025+(i+1)//12,1+(i+1)%12,1)
        r,*_=simulate(data,pred,a,b)
        reset.append(dict(month=str(a)[:7],**r))
    for filename,rows in [('summary',out),('daily',days),('monthly',months),('trades',ledger),('reset',reset)]:
        save(filename+'.csv',rows)
    ev,st=out[2:4]
    repeat=ev['win_months']>=12 and ev['active']>=100 and all(not r['halt'] and r['net']>0 for r in [ev,st])
    target=ev['months']==23 and ev['mean_monthly']>=.20 and not ev['halt']
    save('decision.csv',[dict(repeatable=repeat,monthly20=target,independent3months=False,realtime_paper=False,live_integration=False,approved=False)])
if __name__=='__main__':
    check(sys.argv[1:]==['offline'],'offline only')
    main()
