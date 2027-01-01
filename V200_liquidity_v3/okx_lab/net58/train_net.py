import sys,pathlib
R=pathlib.Path(__file__).resolve().parent
sys.path.append(str(R.parent/'ai58'))
from learn import *
from backtest import px
import csv
from collections import defaultdict
def write(name,rows):
    with (R/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def rows(name):
    with (R/name).open() as f:return list(csv.DictReader(f))
def regime(x):
    if x[18]>=.01 and x[20]>=.55:return 'up'
    if x[18]<=-.01 and x[20]<=.45:return 'down'
    return 'mixed'
def funding(m,u,d,stress=False):
    j,x,k,y,f,first,*_=m
    if u in f:return d*y[u-k,0]*f[u],1,0
    if u<first and u%4==0:return y[u-k,0]*(.0002 if stress else .0001),0,1
    return 0.,0,0
def label(m,t,d,n):
    j,x,k,y,f,first,spec,_=m
    check(t>=j and t>=k and t+n-j<len(x),'label history')
    def fill(v,side):
        return px(v,side,spec[3],.0005) if spec else v*(1+.0005*side)
    entry=fill(x[t-j,3],d)
    exit_price=fill(x[t+n-j,3],-d)
    cost=sum(funding(m,u,d)[0] for u in range(t+2,t+n+1))
    return (d*(exit_price-entry)-.0005*(entry+exit_price)-cost)/entry
def exit_inputs(m,t):
    j,x,k,y,*_=m
    w=x[t-j:t-j+4]
    c=w[:,3]
    return [c[-1]/c[0]-1,c[-1]/c[-2]-1,w[1:,1].max()/c[0]-1,w[1:,2].min()/c[0]-1,
            c[-1]/y[t+3-k,3]-1,np.log1p(np.dot(w[1:,4],c[1:]))]
def fit(x,y):
    model=HistGradientBoostingRegressor(max_iter=50,learning_rate=.055,max_leaf_nodes=8,
        min_samples_leaf=160,l2_regularization=5,early_stopping=False,random_state=71)
    return model.fit(x,np.clip(y,-.1,.1))
def main():
    data=load()
    t,s,X=features(data,hour(END))
    regimes=np.array([regime(x) for x in X])
    Z=np.column_stack([X,np.array([exit_inputs(data[a],i) for i,a in zip(t,s)])])
    labels=np.array([[[label(data[a],i,d,n) for n in (4,8)] for d in (1,-1)] for i,a in zip(t,s)])
    check(np.isfinite(labels).all() and np.isfinite(Z).all(),'not finite')
    cuts=[date(y,m,1) for y in [2024,2025,2026] for m in (1,4,7,10)]+[date(2026,12,1),END]
    folds=[]
    predictions=[]
    for start,end in zip(cuts,cuts[1:]):
        train=(t+9<hour(start))&(t>=hour(start)-540*24)
        test=(t>=hour(start))&(t<hour(end))
        check(t[train].max()+9<t[test].min(),'purge')
        scores=np.full((len(t),6),np.nan)
        models={}
        for group in ('all','up','down','mixed'):
            tr=train if group=='all' else train&(regimes==group)
            te=test if group=='all' else test&(regimes==group)
            check(tr.sum()>=500,'insufficient regime')
            for col in (0,1):
                reg=fit(X[tr],labels[tr,col,1])
                models[group,col,'entry']=reg
                if te.any():scores[te,col if group=='all' else col+2]=reg.predict(X[te])
                if group!='all':
                    reg=fit(Z[tr],labels[tr,col,1]-labels[tr,col,0])
                    models[group,col,'hold']=reg
                    if te.any():scores[te,col+4]=reg.predict(Z[te])
            folds.append(dict(start=start,end_exclusive=end,regime=group,training=tr.sum(),
                       training_symbols=len(set(s[tr])),last_label=t[tr].max()+9,cut=hour(start),test=te.sum()))
        check(np.isfinite(scores[test]).all(),'prediction missing')
        for i in np.flatnonzero(test):
            predictions.append(dict(t=t[i],symbol=s[i],regime=regimes[i],vol=X[i,7],liq=np.expm1(X[i,12]),
                pooled_long=scores[i,0],pooled_short=scores[i,1],long=scores[i,2],short=scores[i,3],
                hold_long=scores[i,4],hold_short=scores[i,5]))
        print(start,train.sum(),test.sum(),flush=True)
    write('folds.csv',folds)
    write('scores.csv',predictions)
    with gzip.open(R/'december_net.pkl.gz','wb') as f:
        pickle.dump(dict(models=models,entry=FEATURES,hold=FEATURES+['pnl3','last','high','low','basis','volume3'],
                         cutoff=str(cuts[-2]),sklearn=sklearn.__version__),f)
    (R/'scores.sha256').write_text(hashlib.sha256((R/'scores.csv').read_bytes()).hexdigest())
if __name__=='__main__':
    check(sys.argv[1:]==['train'],'train only')
    with threadpool_limits(limits=1):
        main()
