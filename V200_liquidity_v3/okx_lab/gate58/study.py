import sys,pathlib
OUT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(OUT.parent/'net58'))
from replay_net import *
from sklearn.ensemble import HistGradientBoostingClassifier

def saveout(name,records):
    with (OUT/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)

def gates(p,other,opposite,expert,down,number,mean):
    if p<.5:return 0
    if other<=max(0,opposite) or abs(expert-other)>.01:return 1
    if down and (number<30 or mean<=0):return 2
    return 3

def learn_filters(data,signals):
    pred,hold=signals
    times,names,X=features(data,hour(END))
    mask=times>=hour(date(2024,1,1))
    t,s,X=times[mask],names[mask],X[mask]
    assert len(t)==sum(map(len,pred.values()))
    Z=[];Y=[];eligible=[]
    for u,a in zip(t,s):
        z=pred[u][a]
        Z.append([z[k] for k in ('long','short','pooled_long','pooled_short')])
        eligible.append(bool(data[a][6] and data[a][7]<=T+u*H and z['liq']>=5e6))
        Y.append([label(data[a],u,d,4 if hold[u+4,a][i]<=0 else 8) for i,d in enumerate((1,-1))])
    X=np.column_stack([X,Z]);Y=np.array(Y);Z=np.array(Z)
    check(np.isfinite(X).all() and np.isfinite(Y).all(),'finite')
    down=(X[:,18]<=-.01)&(X[:,20]<=.45)
    high=X[:,7]>=.01
    chosen=np.where(Z[:,0]>=Z[:,1],0,1)
    audit=[];scores=[];levels={}
    for fold in rows('folds.csv'):
        if fold['regime']!='all' or fold['start']<'2025':continue
        cut=int(fold['cut'])
        tr=(t+9<cut)&(t>=cut-540*24)
        te=(t>=cut)&(t<hour(date.fromisoformat(fold['end_exclusive'])))
        check(max(t[tr])+9<cut,'time')
        for i in range(2):
            model=HistGradientBoostingClassifier(max_iter=45,max_leaf_nodes=7,min_samples_leaf=150,
                learning_rate=.06,l2_regularization=5,early_stopping=False,random_state=71)
            model.fit(X[tr],Y[tr,i]>.001)
            hist={}
            for v in [False,True]:
                use=tr&down&(high==v)&(chosen==i)&eligible&(Z[:,i]>=.004)
                n=int(use.sum());avg=float(Y[use,i].mean()) if n else 0.
                hist[v]=n,avg
                audit.append(dict(start=fold['start'],cut=cut,last=int(max(t[tr])+9),training=tr.sum(),
                    side=['long','short'][i],high=v,n=n,mean=avg,allowed=n>=30 and avg>0))
            idx=np.flatnonzero(te&(chosen==i)&eligible&(Z[:,i]>=.004))
            if not len(idx):continue
            for j,p in zip(idx,model.predict_proba(X[idx])[:,1]):
                level=gates(p,Z[j,2+i],Z[j,3-i],Z[j,i],down[j],*hist[high[j]])
                levels[t[j],s[j]]=level
                scores.append(dict(t=t[j],symbol=s[j],side=i,prob=p,level=level))
        print(fold['start'],len(scores),flush=True)
    saveout('history',audit);saveout('filters',scores)
    return levels

def run():
    data=load();signals=predictions()
    levels=learn_filters(data,signals)
    summaries=[];months=[];daily=[];trades=[];reset=[];groups=[]
    for level,stage in enumerate(['base','profit','agreement','all']):
        sig=({t:{a:z for a,z in group.items() if levels.get((t,a),0)>=level}
              for t,group in signals[0].items()},signals[1])
        for period,start,end in PERIODS[1:]:
            for stress in (False,True):
                r,d,m,l=simulate(data,sig,'dynamic',start,end,stress)
                for dest,items in [(summaries,[r]),(months,m),(daily,d),(trades,l)]:
                    dest.extend(dict(stage=stage,period=period,stress=stress,**x) for x in items)
                if period=='evaluation' and not stress:
                    if not level:
                        old=next(x for x in rows('summary.csv') if x['mode']=='dynamic' and x['period']==period and x['stress']=='False')
                        check(abs(float(old['net'])-r['net'])<1e-6,'baseline')
                    for side in ['long','short']:
                        for high in (False,True):
                            a=[x for x in l if x['regime']=='down' and x['side']==side and
                               (sig[0][hour(date.fromisoformat(x['day']))+x['h']][x['symbol']]['vol']>=.01)==high]
                            groups.append(dict(stage=stage,side=side,high=high,n=len(a),net=sum(x['net'] for x in a)))
                print(stage,period,stress,round(r['net'],2),r['trades'],r['last'])
        for i in range(23):
            a=date(2025+i//12,1+i%12,1);b=date(2025+(i+1)//12,1+(i+1)%12,1)
            r,*_=simulate(data,sig,'dynamic',a,b)
            reset.append(dict(stage=stage,month=str(a)[:7],**r))
    ev,st=summaries[-4:-2]
    decision=[dict(monthly20=not ev['halt'] and ev['months']==23 and ev['avg']>=.2,
        repeated=ev['positive']>=12 and ev['active']>=100 and ev['net']>0 and not ev['halt'],
        stress=not st['halt'] and st['net']>0,independent=False,realtime=False,integrated=False,approved=False)]
    for name,records in zip(['summary','monthly','daily','trades','reset','down','decision'],
                            [summaries,months,daily,trades,reset,groups,decision]):saveout(name,records)

if __name__=='__main__':
    check(sys.argv[1:]==['offline'],'offline only')
    with threadpool_limits(limits=1):run()
