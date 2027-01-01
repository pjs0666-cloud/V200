from pathlib import Path
import sys, tempfile, csv
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'round01'))
import run as previous
from run import pair,engine,choose,fill,load,simulate,PERIODS,hour,np,threadpool_limits,check

def funnel(signals,begin,end):
    scores=[]
    count=0
    for t in range(hour(begin)+2,hour(end),12):
        g=signals[t]
        count+=int(bool(choose(None,g,t,'pair')))
        if len(g)<2:continue
        a,b=[max(g,key=lambda s:g[s][i]) for i in (0,1)]
        if a!=b:scores.append(g[a][0]+g[b][1])
    check(count==sum(x>=.006 for x in scores),'threshold')
    return dict(distinct=len(scores),passed=count,peak=max(scores,default=0.))

def main():
    data=load()
    previous.prices=previous.refs(data)
    fit,folder,sel,op=pair.fit,pair.OUT,engine.select,engine.open_trades
    results=[];months=[]
    try:
        engine.select,engine.open_trades=choose,fill
        with tempfile.TemporaryDirectory() as scratch:
            pair.OUT=Path(scratch)
            for clip in (False,True):
                pair.fit=(lambda x,y:fit(x,np.clip(y,-.02,.02))) if clip else fit
                raw=pair.fit_pairs(data)
                for vol in (False,True):
                    signals={t:{s:z for s,z in g.items() if not vol or z[2]<.01} for t,g in raw.items()}
                    for period,a,b in PERIODS[1:]:
                        diag=funnel(signals,a,b)
                        for stress in (False,True):
                            r,d,m,l=simulate(data,(signals,{}),'pair',a,b,stress)
                            check(len(l)%2==0 and len(l)<=2*diag['passed'],'legs')
                            check(abs(sum(v['net'] for v in m)-r['net'])<1e-6,'account')
                            tag=dict(clip=clip,vol=vol,period=period,stress=stress)
                            results.append(dict(**tag,**diag,**r))
                            months.extend(dict(**tag,**v) for v in m)
    finally:
        pair.fit,pair.OUT,engine.select,engine.open_trades=fit,folder,sel,op
    with (HERE.parent/'round01/summary.csv').open() as f:
        prior=list(csv.DictReader(f))
    for new,old in zip(results[:4]+results[-4:],prior,strict=True):
        check(abs(new['net']-float(old['net']))<1e-6,'reproduction')
    for file,items in [('summary.csv',results),('monthly.csv',months)]:
        with (HERE/file).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(items[0]))
            w.writeheader();w.writerows(items)
    print('PASS reproduction, threshold, legs and ledger',len(results))

if __name__=='__main__':
    check(sys.argv[1:]==['offline'],'offline only')
    with threadpool_limits(limits=1):main()
