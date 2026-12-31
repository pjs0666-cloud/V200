"""Offline funding-spread hypothesis. Hourly OHLC proxy, not live or independent.
Run: python carry.py --data /path/to/user/csv --out results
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

def run(m,L,stress):
    O,H,Lo,C,F=[m.xs(k,axis=1,level=1).to_numpy() for k in ['open','high','low','close','funding']]
    score=m.xs('funding',axis=1,level=1).fillna(0).shift(1).rolling(72).sum().to_numpy()
    i0=m.index.get_loc(pd.Timestamp(START,tz=TZ)); i1=m.index.get_loc(pd.Timestamp(END,tz=TZ)); fee=.0015 if stress else .0007
    q=np.zeros(len(S)); entry=q.copy(); bal=100.; peak=100.; mdd=0.; gross_pnl=fees=funding=0.; liq=halts=0; pending=False; daily=[]; trades=0; start=100.; low=100.; maxpos=0
    def mark(p):return bal+float(q@(p-entry))
    def close(p):
        nonlocal bal,gross_pnl,fees,trades
        pnl=float(q@(p-entry)); f=float(abs(q*p).sum()*fee); bal+=pnl-f;gross_pnl+=pnl;fees+=f;trades+=int(np.count_nonzero(q));q[:]=0;entry[:]=0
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
            ranks=np.argsort(score[i]); longs=ranks[:3]; shorts=ranks[-3:]
            # Long lowest historical funding, short highest; no use of future settlement rates.
            if score[i,shorts].mean()>score[i,longs].mean():
                q[longs]=bal*.4*L/3/op[longs];q[shorts]=-bal*.4*L/3/op[shorts];entry[:]=op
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
    return dict(L=L,stress=stress,days=len(d),return_pct=bal-100,hit5=int((r>=5).sum()),max_complete_month_hit5=int(monthly.loc[monthly.complete,'hit5'].max()),complete_months=int(monthly.complete.sum()),mdd_proxy_pct=mdd*100,worst_day_pct=r.min(),worst_intraday_pct=100*(d.low/d.opening-1).min(),breach_days=int((d.low<d.opening*(1-STOP)).sum()),stop_triggers=halts,liq_proxy=liq,closed_roundtrips=trades,max_positions=maxpos,gross_pnl=gross_pnl,fees=fees,funding_paid=funding),d,monthly

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True);m=load(a.data);rows=[];months=[]
    for L in [1,2,5]:
        for stress in [False,True]:
            row,d,mo=run(m,L,stress);rows.append(row);mo.insert(0,'L',L);mo.insert(1,'stress',stress);months.append(mo);d.to_csv(a.out/f'carry_{L}x_{int(stress)}_daily.csv',index=False)
    pd.DataFrame(rows).to_csv(a.out/'summary.csv',index=False);pd.concat(months).to_csv(a.out/'monthly.csv',index=False);print(pd.DataFrame(rows).round(3).to_string(index=False))
