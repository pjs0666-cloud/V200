"""Offline, hypothetical sessions only. No execution adapter or network."""
import csv,json,math,statistics,sys
from pathlib import Path
from datetime import date,timedelta
from decimal import Decimal as D,ROUND_CEILING,ROUND_FLOOR
import pyarrow.feather as ft
import numpy as np

R=Path(__file__).resolve().parent
DATA=Path.home()/'OKX_V160/user_data/data/okx/futures'
S='BTC ETH SOL XRP DOGE ADA'.split()
H=3600000
ORIGIN=date(2023,1,1)
END=date(2026,12,1)
NAMES=['MOM','CAP','REV','WEEK']
SPLITS=[('dev',date(2023,1,9),date(2024,1,1)),('selection',date(2024,1,1),date(2025,1,1)),('evaluation',date(2025,1,1),END)]
def check(ok,reason):
    if not ok:
        raise ValueError(reason)
def write(name,rows):
    with (R/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def hour(d):
    return (d-ORIGIN).days*24
def load():
    raw=json.loads((R.parent/'public.json').read_text())['data']['instruments?instType=SWAP']
    meta={x['instId']:x for x in raw}
    bars={}
    specs={}
    for s in S:
        x=meta[s+'-USDT-SWAP']
        check(x['ctType']=='linear' and x['ctValCcy']==s and x['settleCcy']=='USDT' and x['ctMult']=='1','spec')
        specs[s]=tuple(D(x[k]) for k in ['ctVal','lotSz','minSz','tickSz','maxMktSz','maxLmtSz','maxLmtAmt'])
        def read(kind):
            a=ft.read_table(DATA/(s+'_USDT_USDT-1h-'+kind+'.feather'))
            t=a[0].cast('int64').to_numpy()
            check(str(a[0].type)=='timestamp[ms, tz=UTC]' and t[0]==1672531200000 and len(t)>=hour(END) and np.all(np.diff(t)==H),'gap')
            p=np.column_stack([a[k].to_numpy() for k in ['open','low','high','close']])
            check(np.all(np.isfinite(p)) and np.all(p>0) and np.all(p[:,1]<=np.minimum(p[:,0],p[:,3])) and np.all(p[:,2]>=np.maximum(p[:,0],p[:,3])),'OHLC')
            return p
        bars[s]=np.column_stack([read('futures')[:,3],read('mark')[:,1:]])
    return bars,specs

def features(bars,i):
    v,score,week={}, {}, {}
    for s in S:
        p=bars[s][i-169:i,0].tolist()
        check(len(p)==169,'history')
        r=[y/x-1 for x,y in zip(p,p[1:])]
        v[s]=max(.001,statistics.pstdev(r[-24:]))
        score[s]=(p[-1]/p[-25]-1)/v[s]
        week[s]=(p[-1]/p[0]-1)/max(.001,statistics.pstdev(r))
    return v,score,week

def weights(f,name):
    v,score,week=f
    key=week if name=='WEEK' else score
    order=sorted(S,key=key.get)
    if name=='REV':
        if key[order[-1]]-key[order[0]]<12:
            return {}
        order.reverse()
    if name=='WEEK' and not all(d*week[s]>0 and d*score[s]>0 for pair,d in [(order[:2],-1),(order[-2:],1)] for s in pair):
        return {}
    check(name in NAMES,'strategy')
    gross=min(1.25 if name=='MOM' else .90,.018/(statistics.median(v.values())*math.sqrt(24)))
    return {s:d*min(.35,gross*.5/v[s]/sum(1/v[k] for k in pair)) for pair,d in [(order[:2],-1),(order[-2:],1)] for s in pair}

def price(mid,d,tick,slip):
    return float((D(str(mid))*(1+D(str(math.copysign(slip,d))))/tick).to_integral_value(
        rounding=ROUND_CEILING if d>0 else ROUND_FLOOR)*tick)

def orders(w,capital,bars,i,spec,slip):
    out={}
    for s,a in w.items():
        ct,lot,mn,tick,mx,lmt,amt=spec[s]
        mid=bars[s][i,0]
        p=price(mid,a,tick,slip)
        n=(D(str(abs(a)*capital))/D(str(p))/ct//lot)*lot
        check(mn<=n<=min(mx,lmt) and n*ct*D(str(p))<=amt,'contract bounds')
        q=math.copysign(float(n*ct),a)
        check(abs(q*p)<=capital*.350001 and abs(p/mid-1)<=.005,'risk guard')
        out[s]=(q,p,float(mid))
    return out

def run(bars,spec,cache,name,start,end,last=6,slip=.0003):
    capital=peak=10000.
    dd=0.
    rows=[]
    ledger=[]
    halt=''
    d=start
    while d<end:
        i=hour(d)
        base=capital
        pos=orders(weights(cache[i],name),capital,bars,i,spec,slip)
        gross=sum(abs(q*p) for q,p,_ in pos.values())
        reason='skip'
        if gross>base*.99:
            halt='budget'
            pos={}
            reason=halt
        if pos:
            reason='scheduled'
            fees=sum(abs(q*p)*.0005 for q,p,_ in pos.values())
            mark=capital-fees+sum(q*(mid-p) for q,p,mid in pos.values())
            peak=max(peak,mark)
            dd=max(dd,1-mark/peak)
            for h in range(1,last+1):
                worst=mark=capital-fees
                exposure=0.
                for s,(q,p,_) in pos.items():
                    _,lo,hi,m=bars[s][i+h]
                    worst+=q*((lo if q>0 else hi)-p)-abs(q)*(hi*(.0005+slip)+float(spec[s][3]))
                    mark+=q*(m-p)
                    exposure+=abs(q)*hi
                if worst<=max(.97*base,.88*peak,.011*exposure) or exposure>1.45*worst:
                    reason='risk'
                    if worst<=max(.88*peak,.011*exposure):
                        halt='drawdown'
                if reason=='risk' or h==last:
                    for s,(q,p,mid) in pos.items():
                        x,lo,hi,_=bars[s][i+h]
                        ref=(min(x,lo) if q>0 else max(x,hi)) if reason=='risk' else x
                        exit_px=price(ref,-q,spec[s][3],slip)
                        before=q*(ref-mid)
                        drag=q*((p-mid)+(ref-exit_px))
                        fee=abs(q)*(p+exit_px)*.0005
                        net=before-drag-fee
                        capital+=net
                        ledger.append(dict(day=str(d),strategy=name,symbol=s,base_qty=q,entry=p,exit=exit_px,exit_hour=h+1,
                            gross=before,slippage_ticks=drag,fees=fee,net=net,reason=reason))
                    break
                peak=max(peak,mark)
                dd=max(dd,1-mark/peak)
        peak=max(peak,capital)
        dd=max(dd,1-capital/peak)
        if dd>=.12:
            halt='drawdown'
        rows.append(dict(day=str(d),strategy=name,equity=capital,ret=capital/base-1,hit=int(capital>=base*1.05),
            requested_gross=gross/base,roundtrips=len(pos),reason=reason,dd=dd,halt=halt))
        if halt:
            break
        d+=timedelta(days=1)
    sums={k:sum(r[k] for r in ledger) for k in ['gross','slippage_ticks','fees','net']}
    check(abs(sums['net']-(capital-10000))<1e-6,'ledger')
    return dict(strategy=name,**sums,mdd=dd,roundtrips=len(ledger),entry_days=len(ledger)//4,
        hits=sum(r['hit'] for r in rows),best=max(r['ret'] for r in rows),last=rows[-1]['day'],halt=halt),rows,ledger

def ceiling(bars,d,last):
    i=hour(d)
    moves=[bars[s][i+last,0]/bars[s][i,0]-1 for s in S]
    # Relaxation: any weights, 45% on each side, allow cash, zero costs.
    return .45*(max(0,max(moves))-min(0,min(moves)))

def main():
    check(sys.argv[1:]==['offline'],'offline only')
    bars,spec=load()
    cache={i:features(bars,i) for i in range(hour(SPLITS[0][1]),hour(END),24)}
    summary=[]
    days=[]
    trades=[]
    monthly=[]
    for split,start,end in SPLITS:
        for scenario,last,slip in [('base8',6,.0003),('cost6',6,.0006),('short4',2,.0003)]:
            for name in NAMES:
                r,rows,ledger=run(bars,spec,cache,name,start,end,last,slip)
                summary.append(dict(period=split,scenario=scenario,**r))
                if scenario=='base8':
                    days.extend(dict(period=split,**x) for x in rows)
                    trades.extend(dict(period=split,**x) for x in ledger)
                    for m in sorted(set(x['day'][:7] for x in rows)):
                        selected=[x for x in rows if x['day'][:7]==m]
                        monthly.append(dict(period=split,strategy=name,month=m,observed=len(selected),
                            hit=sum(x['hit'] for x in selected),net=sum(x['net'] for x in ledger if x['day'][:7]==m),
                            halt=selected[-1]['halt']))
        if split=='selection':
            eligible=[r for r in summary if r['period']==split and r['scenario']=='base8' and r['strategy']!='MOM'
                      and not r['halt'] and r['entry_days']>=30 and r['net']>0]
            write('selection.csv',[dict(pick=max(eligible,key=lambda x:x['net'])['strategy'] if eligible else 'NONE')])
    write('summary.csv',summary)
    write('daily.csv',days)
    write('ledger.csv',trades)
    write('monthly.csv',monthly)
    d=SPLITS[-1][1]
    oracle=[]
    while d<END:
        oracle.append(dict(day=str(d),bound6h=ceiling(bars,d,6),bound2h=ceiling(bars,d,2)))
        d+=timedelta(days=1)
    write('bound.csv',oracle)
    with (R.parent/'ioc_replay'/'isolated_days.csv').open() as f:
        ref=list(csv.DictReader(f))
    checkrows=[]
    for x in ref:
        d=date.fromisoformat(x['start'][:10])
        r,days_,_=run(bars,spec,cache,'MOM',d,d+timedelta(days=1))
        checkrows.append(dict(day=str(d),old=float(x['net']),new=r['net'],delta=r['net']-float(x['net']),
            gross=r['gross'],slip=r['slippage_ticks'],fees=r['fees'],previous_stop=x['stop'],halt=r['halt']))
    write('baseline_check.csv',checkrows)
    for x in summary:
        if x['scenario']=='base8':
            print(x['period'],x['strategy'],round(x['net'],2),round(x['mdd']*100,2),x['roundtrips'],x['hits'],x['halt'])
    print('bounds',len(oracle),sum(x['bound6h']>=.05 for x in oracle),max(x['bound6h'] for x in oracle))
    print('reference',sum(abs(x['delta'])<.01 for x in checkrows),sum(x['gross'] for x in checkrows),sum(x['slip'] for x in checkrows))
if __name__=='__main__':
    main()
