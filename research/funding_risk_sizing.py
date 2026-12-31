"""Offline funding portfolio volatility sizing experiment. Hourly OHLC proxy; reused data, not independent.
Run: python funding_risk_sizing.py --data /path/to/user/csv --out results
"""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
S='BTC ETH SOL DOGE XRP PEPE NEAR STRK HYPE HOME ZEC'.split()
TZ='Asia/Seoul'; START='2026-10-01'; END='2026-12-31'; STOP=.03; MMR=.01

def load(root):
    frames={}
    for s in S:
        d=pd.read_csv(root/f'{s}-USDT-SWAP.csv'); d.index=pd.to_datetime(d.pop('time'),utc=True).dt.tz_convert(TZ)
        d=d.loc[pd.Timestamp(START,tz=TZ)-pd.Timedelta(days=4):pd.Timestamp(END,tz=TZ)]
        assert d.index.is_unique and d.index.to_series().diff().dropna().eq(pd.Timedelta(hours=1)).all()
        assert (d.low>0).all() and (d.low<=d[['open','close']].min(axis=1)).all() and (d.high>=d[['open','close']].max(axis=1)).all()
        interval=4 if s in ['STRK','HOME'] else 8
        events=d.funding.dropna().index
        expected=d.index[(d.index.tz_convert('UTC').hour%interval)==0]
        assert events.equals(expected),s
        frames[s]=d
    m=pd.concat(frames,axis=1); assert m.xs('open',axis=1,level=1).notna().all().all()
    return m

def weights(score, beta, mode):
    ranks=np.argsort(score); longs=ranks[:3]; shorts=ranks[-3:]
    w=np.zeros(len(score)); w[longs]=1/6; w[shorts]=-1/6
    if score[shorts].mean()<=score[longs].mean(): return w*0
    if mode=='beta_hedged':
        # BTC beta equals 1. Offset net portfolio BTC sensitivity with BTC itself.
        w[0]-=float(w@beta)
        gross=abs(w).sum()
        if gross>0: w/=gross
        assert abs(w@beta)<1e-10
    return w

def run(m,L,stress,mode,target_vol=None):
    O,H,Lo,C,F=[m.xs(k,axis=1,level=1).to_numpy() for k in ['open','high','low','close','funding']]
    score=m.xs('funding',axis=1,level=1).fillna(0).shift(1).rolling(72).sum().to_numpy()
    # Only prior completed closes; rolling 72-hour beta, no future returns.
    ret=m.xs('close',axis=1,level=1).pct_change(fill_method=None).shift(1)
    btc=ret['BTC']; var=btc.rolling(72).var()
    beta=ret.rolling(72).cov(btc).div(var,axis=0).to_numpy(); beta[:,0]=1.
    i0=m.index.get_loc(pd.Timestamp(START,tz=TZ)); i1=m.index.get_loc(pd.Timestamp(END,tz=TZ)); fee=.0015 if stress else .0007
    q=np.zeros(len(S)); entry=q.copy(); bal=100.; peak=100.; mdd=0.; gross_pnl=fees=funding=0.; liq=halts=0; pending=False; daily=[]; trades=0; start=100.; low=100.; maxpos=0; exposure=[]
    def mark(p):return bal+float(q@(p-entry))
    def close(p):
        nonlocal bal,gross_pnl,fees,trades
        pnl=float(q@(p-entry)); f=float(abs(q*p).sum()*fee); bal+=pnl-f; gross_pnl+=pnl;fees+=f;trades+=int(np.count_nonzero(q));q[:]=0;entry[:]=0
    for i in range(i0,i1+1):
        t=m.index[i]; op=O[i]; rates=F[i]; event=np.isfinite(rates)
        # Settlement at hourly boundary before reallocation; boundary costs booked to preceding day.
        if q.any():
            cost=float((abs(q[event])*op[event]*np.maximum(abs(rates[event]),.0003)).sum()) if stress else float((q[event]*op[event]*rates[event]).sum())
            bal-=cost;funding+=cost
        if pending:
            close(op);pending=False
        if t.hour==0:
            if q.any():close(op)
            if i>i0:
                low=min(low,bal);daily.append(dict(date=str((t-pd.Timedelta(days=1)).date()),opening=start,closing=bal,return_pct=100*(bal/start-1),low=low));start=bal;low=bal
            if i==i1:break
            if bal<=0:raise ValueError('insolvent')
            if not np.isfinite(beta[i]).all(): raise ValueError('insufficient beta history')
            w=weights(score[i],beta[i],mode)
            # Estimate volatility from 72 previously completed hourly returns.
            sigma=float(np.std(ret.iloc[i-71:i+1].to_numpy() @ w, ddof=1)*np.sqrt(24))
            if not np.isfinite(sigma): raise ValueError('invalid trailing portfolio volatility')
            multiplier=1.0 if target_vol is None else min(1.0,target_vol/max(0.8*L*sigma,1e-12))
            w*=multiplier
            q[:]=bal*.8*L*w/op;entry[:]=op
            exposure.append(dict(date=str(t.date()),mode=mode,net_btc_beta=float(w@beta[i]),gross=float(abs(w).sum()),net_weight=float(w.sum()),scale=multiplier,estimated_daily_vol=sigma*0.8*L*multiplier))
            f=float(abs(q*op).sum()*fee);bal-=f;fees+=f;maxpos=max(maxpos,int(np.count_nonzero(q)))
        bad=np.where(q>=0,Lo[i],H[i]); bad_eq=mark(bad); low=min(low,bad_eq);mdd=max(mdd,1-bad_eq/peak)
        if q.any():
            suspected=(q!=0)&(abs(q*entry)/L+q*(bad-entry)<=abs(q*bad)*(MMR+fee))
            if suspected.any() or bad_eq<=0:
                liq+=int(suspected.sum()) or 1;close(bad)
            elif bad_eq<=start*(1-STOP):
                halts+=1;pending=True
        eq=mark(C[i]);peak=max(peak,eq);mdd=max(mdd,1-eq/peak);low=min(low,eq)
    d=pd.DataFrame(daily);r=d.return_pct
    assert abs(bal-100-gross_pnl+fees+funding)<1e-7
    assert abs((1+r/100).prod()*100-bal)<1e-7
    monthly=d.assign(month=d.date.str[:7],hit=r>=5).groupby('month').agg(days=('date','size'),hit5=('hit','sum'),return_pct=('return_pct',lambda x:100*((1+x/100).prod()-1))).reset_index()
    monthly['complete']=monthly.apply(lambda x:x.days==pd.Period(x.month).days_in_month,axis=1)
    return dict(mode=mode,L=L,stress=stress,target_vol=target_vol,mean_abs_beta=float(pd.DataFrame(exposure).net_btc_beta.abs().mean()),days=len(d),return_pct=bal-100,hit5=int((r>=5).sum()),max_complete_month_hit5=int(monthly.loc[monthly.complete,'hit5'].max()),complete_months=int(monthly.complete.sum()),mdd_proxy_pct=mdd*100,worst_day_pct=r.min(),worst_intraday_pct=100*(d.low/d.opening-1).min(),breach_days=int((d.low<d.opening*(1-STOP)).sum()),stop_triggers=halts,liq_proxy=liq,closed_roundtrips=trades,max_positions=maxpos,gross_pnl=gross_pnl,fees=fees,funding_paid=funding),d,monthly,pd.DataFrame(exposure)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True);m=load(a.data);rows=[];months=[]
    for mode in ['baseline','beta_hedged']:
        for L in [1,2,5]:
            for target in [None,.01,.02]:
                for stress in [False,True]:
                    row,d,mo,exp=run(m,L,stress,mode,target);rows.append(row);mo.insert(0,'mode',mode);mo.insert(1,'L',L);mo.insert(2,'stress',stress);mo.insert(3,'target_vol',target);months.append(mo)
                    label=f'{mode}_{L}x_{target}_{int(stress)}';d.to_csv(a.out/f'{label}_daily.csv',index=False);exp.to_csv(a.out/f'{label}_exposure.csv',index=False)
    pd.DataFrame(rows).to_csv(a.out/'summary.csv',index=False);pd.concat(months).to_csv(a.out/'monthly.csv',index=False);print(pd.DataFrame(rows).round(3).to_string(index=False))
