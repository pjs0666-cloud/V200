import sys,pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from train_net import *

MODES=['pooled','specialist','dynamic']
PERIODS=[('development',date(2024,1,1),date(2025,1,1)),('evaluation',date(2025,1,1),date(2026,12,1)),('recent',date(2026,12,1),END)]
def predictions():
    check((R/'scores.sha256').read_text()==hashlib.sha256((R/'scores.csv').read_bytes()).hexdigest(),'hash')
    pred=defaultdict(dict)
    hold={}
    for r in rows('scores.csv'):
        t=int(r['t']);s=r['symbol']
        check(s not in pred[t],'duplicate')
        hold[t+4,s]=[float(r['hold_long']),float(r['hold_short'])]
        pred[t][s]={k:float(r[k]) for k in ('vol','liq','long','short','pooled_long','pooled_short')}
        pred[t][s]['regime']=r['regime']
    return pred,hold
def select(data,signals,t,mode):
    key='pooled_' if mode=='pooled' else ''
    sides={1:[],-1:[]}
    for s,z in signals.items():
        m=data[s]
        if not m[6] or m[7]>T+t*H or z['liq']<5e6:continue
        long,short=z[key+'long'],z[key+'short']
        d=1 if long>=short else -1
        if max(long,short)>=.004:
            sides[d].append((max(long,short),s,d,z['vol'],z['regime']))
    return [x for group in sides.values() for x in sorted(group,reverse=True)[:2]]
def open_trades(data,candidates,t,cash,slip):
    pos={}
    for expected,s,d,v,reg in candidates:
        j,x,k,y,f,first,spec,_=data[s]
        ct,lot,mn,tick,mx,limit,amt=spec
        ref=x[t-j,3]
        price=px(ref,d,tick,slip)
        low=min(x[t-j-4:t-j,3]*x[t-j-4:t-j,4])
        budget=min(cash*.1,cash*.0015/max(.001,v),low*.001,amt)
        size=math.floor(min(mx,limit,budget/price/ct)/lot)*lot
        if size<mn or abs(price/ref-1)>.005:continue
        q=d*size*ct
        pos[s]=dict(q=q,entry=price,mid=ref,expected=expected,regime=reg,funding=0.,observed=0,estimated=0)
    check(len(pos)<=4 and sum(abs(a['q']*a['entry']) for a in pos.values())<=cash*.400001,'exposure')
    return pos
def simulate(data,signals,mode,start,end,stress=False):
    pred,hold=signals
    slip=.001 if stress else .0005
    cash=peak=10000.
    dd=0.
    trades=[];days=[];months=[]
    halt=False
    d=start
    while d<end:
        base=cash
        count=len(trades)
        locked=False
        for h in (2,14):
            if locked or halt:break
            t=hour(d)+h
            check(t in pred,'missing')
            pos=open_trades(data,select(data,pred[t],t,mode),t,cash,slip)
            if not pos:continue
            cash-=sum(abs(z['q'])*z['entry']*.0005 for z in pos.values())
            equity=cash+sum(z['q']*(z['mid']-z['entry']) for z in pos.values())
            peak=max(peak,equity)
            dd=max(dd,1-equity/peak)
            for u in range(t+1,t+9):
                if not pos:break
                # Hold decision exists only once the first three post-entry bars are closed.
                if mode=='dynamic' and u==t+4:
                    for s,z in pos.items():
                        z['extra']=hold[u,s][int(z['q']<0)]
                worst=cash
                gross=0.
                for s,z in pos.items():
                    j,x,k,y,_,_,spec,_=data[s]
                    q=z['q']
                    o,hi,lo,mark=y[u-k]
                    if u>t+1:
                        unit,obs,est=funding(data[s],u,1 if q>0 else -1,stress)
                        z['funding']+=abs(q)*unit
                        z['observed']+=obs
                        z['estimated']+=est
                    worst+=q*((lo if q>0 else hi)-z['entry'])-z['funding']-abs(q)*(hi*(slip+.0005)+spec[3])
                    gross+=abs(q)*hi
                stop=worst<=max(.88*peak,.011*gross) or gross>1.45*worst
                risk=bool(stop or worst<=.98*base)
                for s,z in list(pos.items()):
                    early=mode=='dynamic' and u==t+4 and z['extra']<=0
                    if not (risk or early or u==t+8):continue
                    j,x,k,y,_,_,spec,_=data[s]
                    q=z['q']
                    ref=x[u-j,3]
                    if risk:ref=min(ref,y[u-k,2]) if q>0 else max(ref,y[u-k,1])
                    out=px(ref,-q,spec[3],slip)
                    before=q*(ref-z['mid'])
                    friction=q*((z['entry']-z['mid'])+(ref-out))
                    fee=abs(q)*(z['entry']+out)*.0005
                    net=before-friction-fee-z['funding']
                    cash+=q*(out-z['entry'])-abs(q)*out*.0005-z['funding']
                    trades.append(dict(day=str(d),symbol=s,h=h,side='long' if q>0 else 'short',entry=h+1,exit=h+1+u-t,
                        regime=z['regime'],qty=q,entry_px=z['entry'],exit_px=out,pred=z['expected'],extra=z.get('extra',''),
                        reason='risk' if risk else 'early' if early else 'normal',gross=before,slippage=friction,
                        fee=fee,funding=z['funding'],obs=z['observed'],est=z['estimated'],net=net))
                    del pos[s]
                eq=cash+sum(z['q']*(data[s][3][u-data[s][2],3]-z['entry'])-z['funding'] for s,z in pos.items())
                peak=max(peak,eq)
                dd=max(dd,1-eq/peak)
                locked=bool(locked or risk or eq<=base*.98)
                halt=bool(halt or stop or eq<=peak*.88)
                if halt or locked:
                    check(not pos,'risk exit pending')
                    break
            check(not pos,'overnight')
        days.append(dict(day=str(d),ret=cash/base-1,net=cash-base,equity=cash,mdd=dd,count=len(trades)-count,halt=halt))
        if halt:break
        d+=timedelta(days=1)
    for month in sorted({z['day'][:7] for z in days}):
        a=[z for z in days if z['day'][:7]==month]
        months.append(dict(month=month,days=len(a),ret=a[-1]['equity']/(a[0]['equity']-a[0]['net'])-1,
                         net=sum(z['net'] for z in a),trades=sum(z['count'] for z in a),halt=a[-1]['halt']))
    totals={k:sum(x[k] for x in trades) for k in ['gross','slippage','fee','funding','obs','est','net']}
    check(abs(totals['net']-cash+10000)<1e-6,'ledger mismatch')
    return dict(**totals,ret=cash/10000-1,mdd=dd,trades=len(trades),early=sum(x['reason']=='early' for x in trades),
        active=sum(x['count']>0 for x in days),months=len(months),positive=sum(x['net']>0 for x in months),
        avg=statistics_mean([x['ret'] for x in months]),halt=halt,last=days[-1]['day']),days,months,trades
def statistics_mean(a):return sum(a)/len(a)
def main():
    data=load();signals=predictions()
    results=[];days=[];months=[];trades=[];resets=[]
    for period,start,end in PERIODS:
        for mode in MODES:
            for stress in (False,True):
                r,d,m,l=simulate(data,signals,mode,start,end,stress)
                for dest,items in [(results,[r]),(days,d),(months,m),(trades,l)]:
                    dest.extend(dict(period=period,mode=mode,stress=stress,**x) for x in items)
                print(period,mode,stress,round(r['net'],2),round(100*r['mdd'],2),r['trades'],r['positive'],r['months'],r['last'])
    for i in range(23):
        a=date(2025+i//12,1+i%12,1);b=date(2025+(i+1)//12,1+(i+1)%12,1)
        for mode in MODES:
            r,*_=simulate(data,signals,mode,a,b)
            resets.append(dict(mode=mode,month=str(a)[:7],**r))
    for file,records in [('summary',results),('monthly',months),('daily',days),('trades',trades),('reset',resets)]:
        write(file+'.csv',records)
    ev,st=[x for x in results if x['period']=='evaluation' and x['mode']=='dynamic']
    write('decision.csv',[dict(repeatable=ev['positive']>=12 and ev['active']>=100 and all(x['net']>0 and not x['halt'] for x in (ev,st)),
        monthly20=ev['months']==23 and not ev['halt'] and ev['avg']>=.2,
        independent3months=False,realtime=False,integrated=False,approved=False)])
if __name__=='__main__':
    check(sys.argv[1:]==['offline'],'offline only')
    main()
