"""Offline research only. Input: original V4 dashboard with embedded OHLCV. No orders or API."""
import argparse,json
from pathlib import Path
import numpy as np,pandas as pd
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

def load(path):
    raw=Path(path).read_text(encoding='utf-8')
    prices=json.JSONDecoder().raw_decode(raw.split('const PRICES=',1)[1])[0]
    frames=[]
    for symbol,item in prices.items():
        d=pd.DataFrame(item['4h'],columns=['time','open','high','low','close','volume','ignored'])
        d['time']=pd.to_datetime(d.time);d=d.sort_values('time').drop_duplicates('time').set_index('time').asfreq('4h')
        c=d.close; r=c.pct_change(fill_method=None)
        d['r1']=r;d['r3']=c.pct_change(3,fill_method=None);d['r6']=c.pct_change(6,fill_method=None);d['r18']=c.pct_change(18,fill_method=None)
        d['vol']=r.rolling(18).std();d['range']=(d.high-d.low)/c;d['body']=(c-d.open)/d.open
        d['volume_rel']=np.log1p(d.volume)-np.log1p(d.volume.rolling(18).median())
        d['ema_gap']=c/c.ewm(span=18,adjust=False).mean()-1
        # Decision after current candle closes; entry next open; exit following open.
        d['target']=d.open.shift(-2)/d.open.shift(-1)-1;d['symbol']=symbol
        frames.append(d.reset_index())
    f=pd.concat(frames,ignore_index=True);features=['r1','r3','r6','r18','vol','range','body','volume_rel','ema_gap']
    f=f.replace([np.inf,-np.inf],np.nan).dropna(subset=features).sort_values(['time','symbol'])
    return f,features

def predictions(f,features):
    out=[]
    for month in pd.period_range('2026-06','2026-12',freq='M'):
        start=month.start_time;end=(month+1).start_time
        # Purge two candles so training outcomes are strictly before first test decision.
        tr=f[(f.time>=start-pd.Timedelta(days=90))&(f.time<start-pd.Timedelta(hours=8))].dropna(subset=['target'])
        te=f[(f.time>=start)&(f.time<end)].copy()
        if tr.empty or te.empty:continue
        # Clip training targets only to reduce influence of extreme moves.
        y=tr.target.clip(-.12,.12)
        models={'ridge':make_pipeline(StandardScaler(),Ridge(alpha=100)), 'tree':HistGradientBoostingRegressor(max_iter=30,max_leaf_nodes=15,min_samples_leaf=150,l2_regularization=10,random_state=42)}
        for n,m in models.items():m.fit(tr[features],y);te[n]=m.predict(te[features])
        te['ensemble']=(te.ridge+te.tree)/2
        # Simple fixed score scalings, not trained or tuned on test months.
        te['trend']=te.r3/3;te['reversion']=-te.r1/2
        out.append(te[['time','symbol','target','ridge','tree','ensemble','trend','reversion']])
    return pd.concat(out,ignore_index=True)

def simulate(p,model,cost,threshold=.006):
    # Fixed 20% combined notional cap, at most 2 equally sized candidates, no forced trades.
    # Approximate KST candle labels inherited from dashboard, not independently verified.
    s=p.assign(score=p[model].abs()).loc[lambda d:d.score>=threshold].sort_values(['time','score'],ascending=[True,False]).groupby('time',sort=False).head(2).copy()
    s['pnl_fraction']=.10*(np.sign(s[model])*s.target-cost)
    times=pd.Index(p.time.unique()).sort_values()
    fractions=s.groupby('time').pnl_fraction.sum().reindex(times,fill_value=0)
    equity_series=100*(1+fractions).cumprod(); equity=float(equity_series.iloc[-1]);peak=equity_series.cummax().clip(lower=100);mdd=float((1-equity_series/peak).max())
    prior=equity_series.shift(1,fill_value=100)
    l=pd.DataFrame({'exit_time':s.time+pd.Timedelta(hours=8),'net_usdt':s.pnl_fraction*s.time.map(prior)})
    e=pd.DataFrame({'exit_time':times+pd.Timedelta(hours=8),'equity':equity_series.values})
    e['month']=e.exit_time.dt.to_period('M');monthly=[];prev=100.
    for month,g in e.groupby('month'):
        final=g.equity.iloc[-1];n=int((l.exit_time.dt.to_period('M')==month).sum()) if len(l) else 0
        monthly.append({'model':model,'cost_pct':cost*100,'month':str(month),'return_pct':100*(final/prev-1),'trades':n,'partial':str(month) in ('2026-12',) or g.exit_time.min()>month.start_time+pd.Timedelta(hours=4)});prev=final
    elapsed=(e.exit_time.max()-e.exit_time.min()).total_seconds()/86400+1/6
    summary={'model':model,'cost_pct':cost*100,'return_pct':equity-100,'close_mdd_pct':100*mdd,'trades':len(l),'trades_day':len(l)/elapsed,'win_pct':100*(l.net_usdt>0).mean() if len(l) else None,'full_months_ge5':sum(not z['partial'] and z['return_pct']>=5 for z in monthly)}
    return summary,monthly

def main():
    a=argparse.ArgumentParser();a.add_argument('dashboard');a.add_argument('--out',default='.');args=a.parse_args();out=Path(args.out);out.mkdir(exist_ok=True,parents=True)
    f,features=load(args.dashboard);p=predictions(f,features);summ=[];month=[]
    for model in ['trend','reversion','ridge','tree','ensemble']:
        for cost in [.003,.005]:
            s,m=simulate(p,model,cost);summ.append(s);month+=m
    pd.DataFrame(summ).to_csv(out/'summary.csv',index=False);pd.DataFrame(month).to_csv(out/'monthly.csv',index=False)
    print('symbols',f.symbol.nunique(),'eligible_rows',len(f),'test_rows',len(p),'test_period',p.time.min(),p.time.max());print(pd.DataFrame(summ).to_string(index=False))
if __name__=='__main__':main()
