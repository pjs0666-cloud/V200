import argparse,itertools
from pathlib import Path
import numpy as np,pandas as pd
from base import load,predictions

def main():
 a=argparse.ArgumentParser();a.add_argument('dashboard');a.add_argument('--out',default='.');args=a.parse_args();out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
 f,features=load(args.dashboard);p=predictions(f,features);f=f.sort_values(['symbol','time']);f['proxy']=f.close*f.volume
 for w in (18,42,84):f['liq'+str(w)]=f.groupby('symbol').proxy.transform(lambda x:x.rolling(w,min_periods=w).median().shift(1))
 p=p.merge(f[['time','symbol','liq18','liq42','liq84']],on=['time','symbol'],validate='one_to_one')
 for w in (18,42,84):p['rank'+str(w)]=p.groupby('time')['liq'+str(w)].rank(method='first',ascending=False)
 p['exit']=p.time+pd.Timedelta(hours=8);p=p[(p.exit>=pd.Timestamp('2026-07-01'))&(p.exit<=f.time.max())];times=pd.DatetimeIndex(p.exit.unique()).sort_values();days=times.normalize();split=pd.Timestamp('2026-11-01');rows=[];monthly=[]
 for w,k,t,agree in itertools.product((18,42,84),(15,20,25,30,40),(.004,.006,.008),(False,True)):
  q=p[(p['rank'+str(w)]<=k)&(p.ensemble.abs()>=t)].copy()
  if agree:q=q[np.sign(q.ridge)==np.sign(q.tree)]
  q['score']=q.ensemble.abs();q=q.sort_values(['time','score','symbol'],ascending=[True,False,True]).groupby('time',sort=False).head(2).copy();missing=int(q.target.isna().sum());q=q.dropna(subset=['target']);q['gross']=np.sign(q.ensemble)*q.target
  for cost in (.003,.005):
   name=f'w{w}_k{k}_t{t:.3f}_agree{int(agree)}';r=(.1*(q.gross-cost)).groupby(q.exit).sum().reindex(times,fill_value=0)
   for period,mask in [('all',times>=times.min()),('jul_oct',times<split),('nov_dec',times>=split)]:
    s=r[mask];d=(1+s).groupby(s.index.normalize()).prod()-1;eq=(1+s).cumprod();rows.append(dict(name=name,window_hours=w*4,top_k=k,threshold=t,agreement=agree,cost_pct=cost*100,period=period,return_pct=100*(eq.iloc[-1]-1),mdd_pct=100*(1-eq/eq.cummax().clip(lower=1)).max(),missing_selected_all=missing,trades=int(q.exit.isin(s.index).sum()),days_ge10=int((d>=.1).sum()),best_day_pct=100*d.max(),worst_day_pct=100*d.min(),days=len(d)))
   monthly.extend(dict(name=name,cost_pct=cost*100,month=str(m),return_pct=100*(v-1)) for m,v in (1+r).groupby(days.to_period('M')).prod().items())
 df=pd.DataFrame(rows);df.to_csv(out/'summary.csv',index=False);pd.DataFrame(monthly).to_csv(out/'monthly.csv',index=False)
 tr=df[(df.period=='jul_oct')&(df.cost_pct==.5)].copy();tr['score']=tr.return_pct-tr.mdd_pct;sel=tr.sort_values(['score','name'],ascending=[False,True]).iloc[0]['name'];base='w42_k20_t0.006_agree0';print('selected',sel,'baseline',base,'rows',len(df),'symbols',f.symbol.nunique());print(df[df.name.isin([sel,base])].to_string(index=False));print('retrospective top',df[(df.period=='all')&(df.cost_pct==.3)].sort_values('return_pct',ascending=False).head(3).to_string(index=False));pd.DataFrame({'role':['baseline','selected_by_jul_oct_cost_0.5_return_minus_mdd'],'name':[base,sel]}).to_csv(out/'selection.csv',index=False)
if __name__=='__main__':main()
