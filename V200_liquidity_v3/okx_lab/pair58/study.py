import sys,pathlib
OUT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(OUT.parent/'net58'))
import replay_net as engine
from replay_net import *

def out(name,items):
    with (OUT/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]))
        w.writeheader();w.writerows(items)

def subbars(t,s,data):
    extra=np.full((len(t),2),np.nan);audit=[]
    for a in data:
        idx=np.where(s==a)[0]
        for col,n in enumerate((5,15)):
            tab=ft.read_table(DATA/(a+'_USDT_USDT-'+str(n)+'m-futures.feather'),columns=['date','open','close'])
            check(str(tab[0].type)=='timestamp[ms, tz=UTC]','utc')
            stamp=tab[0].cast('int64').to_numpy()
            check(np.all(np.diff(stamp)>0) and np.all(stamp%(n*60000)==0),'timestamps')
            key=T+t[idx]*H-n*60000
            j=np.searchsorted(stamp,key)
            ok=stamp[j.clip(max=len(stamp)-1)]==key
            o=tab[1].to_numpy();c=tab[2].to_numpy()
            check(np.all(o>0) and np.all(c>0),'price')
            extra[idx[ok],col]=c[j[ok]]/o[j[ok]]-1
            audit.append(dict(symbol=a,minutes=n,start_ms=stamp[0],last_ms=stamp[-1],missing_signals=sum(~ok)))
    out('source',audit)
    return extra

def fit_pairs(data):
    t,s,x=features(data,hour(END))
    x=np.column_stack([x,subbars(t,s,data)])
    valid=np.isfinite(x).all(1)
    y=np.array([[label(data[a],u,d,8) for d in (1,-1)] for a,u in zip(s,t)])
    ts,b=np.unique(t,return_index=True)
    for i,j in zip(b,np.r_[b[1:],len(t)]):
        center=np.median((y[i:j,0]-y[i:j,1])/2)
        y[i:j]-=[center,-center]
    pred={};log=[]
    for fold in rows('folds.csv'):
        if fold['regime']!='all' or fold['start']<'2025':continue
        cut=int(fold['cut'])
        tr=valid&(t+9<cut)&(t>=cut-540*24)
        te=(t>=cut)&(t<hour(date.fromisoformat(fold['end_exclusive'])))
        check(t[tr].max()+9<t[te].min(),'purge')
        scores=np.full_like(y,np.nan)
        for k in range(2):
            scores[te&valid,k]=fit(x[tr],y[tr,k]).predict(x[te&valid])
        log.append(dict(start=fold['start'],n=tr.sum(),symbols=len(set(s[tr])),last=t[tr].max()+9,cut=cut))
        for i in np.flatnonzero(te):
            u=t[i];a=s[i];m=data[a]
            g=pred.setdefault(u,{})
            if valid[i] and m[6] and m[7]<=T+u*H and np.expm1(x[i,12])>=5e6:
                g[a]=(scores[i,0],scores[i,1],x[i,7])
    out('folds',log)
    return pred

def choose(data,g,t,mode):
    if len(g)<2:return []
    a,b=[max(g,key=lambda s:g[s][k]) for k in (0,1)]
    if a==b or g[a][0]+g[b][1]<.006:return []
    vol=max(g[a][2],g[b][2])
    return [(g[a][0],a,1,vol,'pair'),(g[b][1],b,-1,vol,'pair')]

def balanced(data,candidates,t,cash,slip):
    p=open_trades(data,candidates,t,cash,slip)
    if len(p)!=2:return {}
    a,b=[z['entry']*z['q'] for z in p.values()]
    return p if a*b<0 and abs(a+b)<=.05*max(abs(a),abs(b)) else {}

def run():
    data=load();pred=fit_pairs(data)
    summary=[];monthly=[];ledger=[]
    engine.select,engine.open_trades=choose,balanced
    try:
        for period,start,end in PERIODS[1:]:
            for stress in (False,True):
                r,d,m,l=simulate(data,(pred,{}),'pair',start,end,stress)
                for i in range(0,len(l),2):
                    a,b=l[i:i+2]
                    check(a['day']==b['day'] and a['h']==b['h'] and a['qty']*b['qty']<0,'pair')
                for dest,items in [(summary,[r]),(monthly,m),(ledger,l)]:
                    dest.extend(dict(period=period,stress=stress,**z) for z in items)
                print(period,stress,r['net'],r['trades'],r['halt'])
    finally:
        engine.select,engine.open_trades=select,open_trades
    out('summary',summary);out('monthly',monthly)
    if ledger:out('ledger',ledger)
    out('decision',[dict(monthly20=summary[0]['months']==23 and not summary[0]['halt'] and summary[0]['avg']>=.2,
        independent=False,realtime=False,approved=False)])
if __name__=='__main__':
    check(sys.argv[1:]==['offline'],'offline')
    with threadpool_limits(limits=1):run()
