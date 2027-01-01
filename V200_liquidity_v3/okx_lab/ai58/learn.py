import sys,csv,json,math,hashlib,pickle,gzip
from datetime import date,timedelta
from pathlib import Path
import numpy as np
import pyarrow.feather as ft
from sklearn.ensemble import RandomForestClassifier,HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
import sklearn

ROOT=Path(__file__).resolve().parent
DATA=Path.home()/'OKX_V160/user_data/data/okx/futures'
EPOCH=date(2023,1,1)
T,H=1672531200000,3600000
END=date(2026,12,24)
def hour(d):return (d-EPOCH).days*24
def day(h):return str(EPOCH+timedelta(days=int(h)//24))
def check(x,why):
    if not x:raise ValueError(why)
def save(name,rows):
    with (ROOT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def read(name):
    with (ROOT/name).open() as f:return list(csv.DictReader(f))
def table(s,k):
    a=ft.read_table(DATA/(s+'_USDT_USDT-1h-'+k+'.feather'))
    t=a[0].cast('int64').to_numpy()
    check(str(a[0].type)=='timestamp[ms, tz=UTC]' and np.all(t%H==0) and np.all(np.diff(t)>0),s)
    idx=(t-T)//H
    if k=='funding_rate':
        rates=a[1].to_numpy()
        check(np.all(np.abs(rates)<.1) and np.all(np.isin(np.diff(idx),[1,2,4,8])),s+' funding')
        return dict(zip(idx.tolist(),rates.tolist()))
    check(np.all(np.diff(idx)==1) and idx[-1]>=hour(END)-1,s+' gap')
    cols=['open','high','low','close']+(['volume'] if k=='futures' else [])
    x=np.column_stack([a[n].to_numpy() for n in cols])
    check(np.isfinite(x).all() and (x[:,:4]>0).all() and np.all(x[:,1]>=x[:,[0,3]].max(1)) and np.all(x[:,2]<=x[:,[0,3]].min(1)),s+' OHLC')
    return int(idx[0]),x

def load():
    meta={x['instId']:x for x in json.loads((ROOT.parent/'public.json').read_text())['data']['instruments?instType=SWAP']}
    info={}
    for path in sorted(DATA.glob('*_USDT_USDT-1h-futures.feather')):
        s=path.name.split('_')[0]
        j,x=table(s,'futures')
        k,y=table(s,'mark')
        check((x[:,4]>=0).all(),s+' volume')
        f=table(s,'funding_rate')
        spec=None
        m=meta.get(s+'-USDT-SWAP')
        if m and m['ctType']=='linear' and m['ctValCcy']==s and m['ctMult']=='1' and m['state']=='live' and m['settleCcy']=='USDT':
            spec=tuple(float(m[v]) for v in ['ctVal','lotSz','minSz','tickSz','maxMktSz','maxLmtSz','maxLmtAmt'])
            check(all(z>0 for z in spec),'spec')
        info[s]=(j,x,k,y,f,min(f),spec,int(m['listTime']) if spec else None)
    check(len(info)==58,'universe')
    for x in read('../integrated/funding/coverage.csv'):
        if x['symbol']=='BTC' and x['rate']:
            from datetime import datetime
            t=(int(datetime.fromisoformat(x['time']).timestamp()*1000)-T)//H
            r=float(x['rate'])
            f=info['BTC'][4]
            check(abs(f.get(t,r)-r)<1e-12,'rate conflict')
            f[t]=r
    a=info['BTC']
    info['BTC']=(*a[:5],min(a[4]),*a[6:])
    return info

FEATURES=['r1','r4','r12','r24','r72','r168','vol8','vol24','vol168','span24','close_location','volume_ratio','log_liquidity','body','distance_mean','upper_wick','lower_wick','session','btc24','btc4','breadth24','relative24','relative4','rank24','market_vol']
def features(data,until):
    chunks=[]
    times=[]
    names=[]
    for s,(j,x,*_) in data.items():
        # t denotes the first hour not yet observed.
        t=np.arange(j+169,min(until,j+len(x)+1))
        t=t[(t%24==2)|(t%24==14)]
        if not len(t):continue
        i=t-j-1
        check((i>=168).all(),'lag boundary')
        o,h,l,c,v=x.T
        def window(a,n):
            return np.lib.stride_tricks.sliding_window_view(a,n)[i-n+1]
        ret=np.r_[0,c[1:]/c[:-1]-1]
        ret[0]=0
        peak=window(h,24).max(1)
        low=window(l,24).min(1)
        liq=window(v*c,24)
        span=np.maximum(h[i]-l[i],1e-15)
        z=np.column_stack([*[c[i]/c[i-n]-1 for n in (1,4,12,24,72,168)],
            *[window(ret,n).std(1) for n in (8,24,168)],peak/low-1,(c[i]-low)/np.maximum(peak-low,1e-15),
            liq[:,-4:].mean(1)/np.maximum(liq.mean(1),1),np.log1p(liq.sum(1)),c[i]/o[i]-1,
            c[i]/window(c,24).mean(1)-1,(h[i]-np.maximum(o[i],c[i]))/span,(np.minimum(o[i],c[i])-l[i])/span,t%24])
        times.extend(t);names.extend([s]*len(t));chunks.append(z)
    times=np.array(times);names=np.array(names)
    order=times.argsort(kind='stable')
    times,names=times[order],names[order]
    z=np.vstack(chunks)[order]
    extra=np.empty((len(z),7))
    ts,starts=np.unique(times,return_index=True)
    for a,b in zip(starts,np.r_[starts[1:],len(z)]):
        w=z[a:b]
        btc=w[names[a:b]=='BTC'][0]
        extra[a:b]=np.column_stack([np.full(len(w),btc[3]),np.full(len(w),btc[1]),np.full(len(w),np.mean(w[:,3]>0)),
              w[:,3]-np.median(w[:,3]),w[:,1]-np.median(w[:,1]),w[:,3].argsort().argsort()/max(1,len(w)-1),np.full(len(w),w[:,7].mean())])
    X=np.column_stack([z,extra])
    check(np.isfinite(X).all() and X.shape[1]==len(FEATURES),'features')
    return times,names,X

def fit_predict(data):
    t,s,X=features(data,hour(END))
    y=np.array([data[a][1][i-data[a][0]+8,3]/data[a][1][i-data[a][0],3]-1 for i,a in zip(t,s)])
    cuts=[date(year,month,1) for year in [2024,2025,2026] for month in (1,4,7,10)]+[date(2026,12,1),END]
    folds=[];pred=[]
    for start,end in zip(cuts,cuts[1:]):
        train=(t+9<hour(start))&(t>=hour(start)-540*24)
        test=(t>=hour(start))&(t<hour(end))
        check(t[train].max()+9<t[test].min(),'purge')
        rf=RandomForestClassifier(n_estimators=48,max_depth=7,min_samples_leaf=100,max_features='sqrt',random_state=71,n_jobs=1)
        reg=HistGradientBoostingRegressor(max_iter=65,max_leaf_nodes=10,learning_rate=.07,min_samples_leaf=120,l2_regularization=3,early_stopping=False,random_state=71)
        rf.fit(X[train],y[train]>0)
        reg.fit(X[train],np.clip(y[train],-.1,.1))
        p=rf.predict_proba(X[test])[:,1]
        mu=reg.predict(X[test])
        folds.append(dict(begin=start,end_exclusive=end,train_rows=train.sum(),train_names=len(set(s[train])),
            last_label_hour=t[train].max()+9,first_test_hour=t[test].min(),test_rows=test.sum(),test_names=len(set(s[test])),
            direction_accuracy=np.mean((p>.5)==(y[test]>0)),up_rate=(y[test]>0).mean(),mae=np.mean(abs(y[test]-mu))))
        print(start,train.sum(),len(set(s[train])),test.sum(),flush=True)
        for i,prob,mean in zip(np.flatnonzero(test),p,mu):
            pred.append(dict(hour=t[i],symbol=s[i],probability=prob,forecast=mean,vol=X[i,7],liquidity=np.expm1(X[i,12])))
    save('folds.csv',folds)
    save('forecasts.csv',pred)
    save('importance.csv',[dict(feature=k,forest_importance=v) for k,v in sorted(zip(FEATURES,rf.feature_importances_),key=lambda kv:-kv[1])])
    with gzip.open(ROOT/'december_models.pkl.gz','wb') as f:
        pickle.dump(dict(classifier=rf,regressor=reg,features=FEATURES,sklearn=sklearn.__version__,cutoff=str(cuts[-2])),f)
    (ROOT/'forecast.sha256').write_text(hashlib.sha256((ROOT/'forecasts.csv').read_bytes()).hexdigest())
if __name__=='__main__':
    check(sys.argv[1:]==['train'],'train only')
    with threadpool_limits(limits=1):
        fit_predict(load())
