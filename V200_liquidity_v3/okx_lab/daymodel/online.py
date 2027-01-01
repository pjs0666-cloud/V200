import sys,pathlib,statistics
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from model import *

def learn(data,events,end):
    history={-1:[],1:[]}
    decisions={}
    audit=[]
    d=SPLITS[0][1]
    while d<end:
        t,picks=choose(events,d,'both')
        chosen=[]
        samples={-1:[],1:[]}
        for s,r,v,liq in picks:
            g=1 if r>0 else -1
            past=[(day,x) for day,x in history[g] if (d-day).days<=180]
            check(all(day<d for day,_ in past),'future')
            values=[x for day,x in past]
            mean=statistics.mean(values) if values else 0
            se=statistics.stdev(values)/math.sqrt(len(values)) if len(values)>1 else 1.
            direction=0
            if len(values)>=30 and abs(mean)>max(.005,se):
                direction=1 if mean>0 else -1
                chosen.append((s,-direction,v,liq))
            audit.append(dict(day=str(d),symbol=s,group=g,train_days=len(values),latest=str(past[-1][0]) if past else '',
                              mean=mean,se=se,direction=direction))
        decisions[d]=(t,chosen)
        # Append outcomes only after freezing all decisions. No same-day training.
        for s,r,v,liq in picks:
            j,x,*_=data[s]
            ret=x[t+9-j,3]/x[t+1-j,3]-1
            samples[1 if r>0 else -1].append(float(max(-.1,min(.1,ret))))
        for g,z in samples.items():
            if z:history[g].append((d,statistics.mean(z)))
        d+=timedelta(days=1)
    return decisions,audit

def main():
    data=load()
    events=signals(data)
    decisions,audit=learn(data,events,END)
    write('online_signals.csv',audit)
    results=[]
    monthly=[]
    days=[]
    trades=[]
    for period,start,end in SPLITS:
        for slip in (.0005,.001):
            r,m,d,f=simulate(data,events,'online',start,end,slip,decisions)
            results.append(dict(period=period,bp=round(slip*10000),**r))
            for target,rows in ((monthly,m),(days,d),(trades,f)):
                target.extend(dict(period=period,bp=round(slip*10000),**x) for x in rows)
            print(period,slip,round(r['net'],2),round(100*r['mdd'],2),r['active'],r['positive_months'],r['months'],r['stopped'])
    for file,rows in [('online_summary',results),('online_months',monthly),('online_days',days),('online_trades',trades)]:
        write(file+'.csv',rows)
if __name__=='__main__':
    check(sys.argv[1:]==['backtest'],'offline only')
    main()
