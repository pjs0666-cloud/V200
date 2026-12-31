"""Exploratory residual momentum/reversal. Offline, no order API.
Uses known funding from user CSV, 5m marks and 15m completed signals.
Not independent data, exchange margin and execution not validated.
"""
import argparse, json, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
S=['BTC','ETH','SOL','DOGE','XRP','PEPE','NEAR','STRK','HYPE','HOME','ZEC']
TZ='Asia/Seoul'; START='2026-12-05'; END='2026-12-31'; STOP=.03; MMR=.01

def load(root):
    parts=[]; rates=[]
    with zipfile.ZipFile(root/'HBAR-USDT-SWAP_5m.zip') as z:
        for s in S:
            d=pd.read_csv(z.open(s+'-USDT-SWAP_5m.csv'));d.index=pd.to_datetime(d.ts,unit='ms',utc=True).dt.tz_convert(TZ)
            assert len(d)==8640 and d.index.is_unique and d.index.to_series().diff().dropna().eq(pd.Timedelta(minutes=5)).all() and d.confirm.eq(1).all()
            assert (d.low>0).all() and (d.low<=d[['open','close']].min(axis=1)).all() and (d.high>=d[['open','close']].max(axis=1)).all()
            parts.append(d[['open','high','low','close','quote_volume_usdt']])
            h=pd.read_csv(root/(s+'-USDT-SWAP.csv'));h.index=pd.to_datetime(h.time,utc=True).dt.tz_convert(TZ)
            f=h.funding.dropna();f=f.loc[pd.Timestamp(START,tz=TZ):pd.Timestamp(END,tz=TZ)]
            expected=pd.date_range(f.index[0],f.index[-1],freq='4h' if s in ['STRK','HOME'] else '8h');assert f.index.equals(expected)
            assert (f.index[0]-pd.Timestamp(START,tz=TZ))<pd.Timedelta(hours=8) and (pd.Timestamp(END,tz=TZ)-f.index[-1])<=pd.Timedelta(hours=8)
            rates.append(f)
    m=pd.concat(parts,axis=1,keys=S); assert not m.isna().any().any()
    fund=pd.concat(rates,axis=1,keys=S).reindex(m.index)
    # Bar at t summarizes [t-15m,t); completed when entering at t.
    c=m.xs('close',level=1,axis=1).resample('15min',label='right',closed='left').last()
    r=np.log(c).diff(); b=r.BTC
    beta=r.rolling(192).cov(b).div(b.rolling(192).var(),axis=0).shift(16)
    r4=np.log(c/c.shift(16)); residual=r4-beta.mul(r4.BTC,axis=0)
    score=residual.div(residual.rolling(192).std().shift(16).clip(lower=.001))
    vol=m.xs('quote_volume_usdt',level=1,axis=1).rolling(288).sum().shift(1)
    return m,fund,score,vol

def run(m,fund,score,vol,mode,L,stress):
    fee=.0015 if stress else .0007; gross=.8*L
    i0=m.index.get_loc(pd.Timestamp(START,tz=TZ)); i1=m.index.get_loc(pd.Timestamp(END,tz=TZ));
    O,H,Lo,C=[m.xs(k,level=1,axis=1).to_numpy() for k in ['open','high','low','close']]
    F=fund.to_numpy(); V=vol.to_numpy(); q=np.zeros(len(S)); entry=q.copy(); trade_fund=q.copy(); bal=100.; peak=100.; dd=0.; worst=0.; daily=[]; trades=[]; costs=0.; funding=0.; gross_pnl=0.; liq=0; halts=0; maxpos=0; breaches=0; pending=False; blocked=False; day_open=100.; day_low=100.; day_start=100.; last=100.; max_margin=0.; entry_t=None
    def mark(px):return bal+float(q@(px-entry))
    def close(px,t,reason):
        nonlocal bal,costs,gross_pnl,q,entry,entry_t
        for j in np.flatnonzero(q):
            pnl=q[j]*(px[j]-entry[j]); cost=abs(q[j]*px[j])*fee;bal+=pnl-cost;costs+=cost;gross_pnl+=pnl
            trades.append(dict(symbol=S[j],entry=str(entry_t),exit=str(t),side='long' if q[j]>0 else 'short',notional=abs(q[j]*entry[j]),gross_pnl=pnl,entry_cost=abs(q[j]*entry[j])*fee,exit_cost=cost,funding=trade_fund[j],net=pnl-abs(q[j]*entry[j])*fee-cost-trade_fund[j],reason=reason))
        q[:]=0;entry[:]=0;trade_fund[:]=0;entry_t=None
    for i in range(i0,i1):
        t=m.index[i]; op=O[i]
        if t.hour==0 and t.minute==0:
            if i>i0:daily.append(dict(date=str((t-pd.Timedelta(days=1)).date()),opening=day_start,closing=last,return_pct=(last/day_start-1)*100,low=day_low,halt=int(blocked)))
            day_start=last;day_open=last;day_low=last;blocked=False
        # Funding is booked against positions carried into the event, before new entry.
        if q.any():
            rates=F[i];mask=np.isfinite(rates)&(q!=0)
            charges=np.abs(q[mask])*op[mask]*np.maximum(np.abs(rates[mask]),.0003) if stress else q[mask]*op[mask]*rates[mask]; paid=float(charges.sum());trade_fund[mask]+=charges;bal-=paid;funding+=paid
        # A stop triggered on previous candle exits at the next open; gaps may exceed it.
        if pending:
            close(op,t,'daily_stop');pending=False;blocked=True
        if t.minute==0 and t.hour%4==0:
            if q.any():close(op,t,'scheduled')
            eq=bal
            if not blocked and eq>0:
                z=score.loc[t].to_numpy().copy()*(1 if mode=='momentum' else -1)
                eligible=np.isfinite(z)&(V[i]>=1_000_000);eligible[0]=False
                longs=[j for j in np.argsort(-np.nan_to_num(z,nan=-1e9)) if eligible[j] and z[j]>=1][:3]
                shorts=[j for j in np.argsort(np.nan_to_num(z,nan=1e9)) if eligible[j] and z[j]<=-1][:3]
                if longs and shorts:
                    for js,side in [(longs,1),(shorts,-1)]:
                        for j in js:q[j]=side*eq*gross/(2*len(js)*op[j]);entry[j]=op[j]
                    entry_t=t;ec=float(np.sum(abs(q)*op))*fee;bal-=ec;costs+=ec;maxpos=max(maxpos,len(longs)+len(shorts));max_margin=max(max_margin,float(np.sum(abs(q)*op))/(eq*L))
        # Worst simultaneous intrabar move (conservative; price extrema need not coincide).
        bad=np.where(q>=0,Lo[i],H[i]); bad_eq=mark(bad);day_low=min(day_low,bad_eq);worst=min(worst,bad_eq/day_open-1);dd=max(dd,1-bad_eq/peak)
        if q.any():
            notion=np.abs(q)*entry; isolated_margin=notion/L; adverse=q*(bad-entry); suspected=(q!=0)&(isolated_margin+adverse<=np.abs(q)*bad*(MMR+fee))
            if suspected.any() or bad_eq<=0:
                liq+=int(suspected.sum()) or 1;close(bad,t,'liquidation_proxy');blocked=True
            elif bad_eq<=day_open*(1-STOP) and not blocked:
                halts+=1;pending=True;blocked=True
        if bad_eq<day_open*(1-STOP):breaches+=1
        last=mark(C[i]);peak=max(peak,last);dd=max(dd,1-last/peak);day_low=min(day_low,last)
        if last<=0:raise RuntimeError('insolvent: stop model')
    if q.any():close(C[i1-1],m.index[i1],'cutoff');last=bal
    daily.append(dict(date=str((m.index[i1]-pd.Timedelta(days=1)).date()),opening=day_start,closing=last,return_pct=(last/day_start-1)*100,low=min(day_low,last),halt=int(blocked)))
    d=pd.DataFrame(daily); tr=pd.DataFrame(trades);assert abs(np.prod(1+d.return_pct/100)*100-last)<1e-7;assert abs(100+gross_pnl-costs-funding-last)<1e-6
    closed=tr[tr.reason!='cutoff'] if len(tr) else tr
    nettrade=tr.net if len(tr) else pd.Series(dtype=float); assert abs(nettrade.sum()-(last-100))<1e-6
    pf=float(nettrade[nettrade>0].sum()/-nettrade[nettrade<0].sum()) if (nettrade<0).any() else None
    row=dict(mode=mode,leverage_assumed=L,gross_target=gross,stress=stress,days=len(d),return_pct=last-100,mdd_conservative_pct=dd*100,worst_intraday_pct=worst*100,hit5=int((d.return_pct>=5).sum()),loss_days=int((d.return_pct<0).sum()),closed_roundtrips=len(closed),roundtrips_per_day=len(closed)/len(d),max_positions=maxpos,stop_triggers=halts,breach_bars=breaches,liquidation_proxy=liq,gross_pnl=gross_pnl,costs=costs,funding=funding,pf_net=pf,top5_net_usdt=float(nettrade.nlargest(5).clip(lower=0).sum()),worst_close_day_pct=float(d.return_pct.min()),intraday_breach_days=int((d.low<d.opening*(1-STOP)).sum()),max_margin_fraction=max_margin,full_months=0)
    return row,d,tr

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True);m,f,s,v=load(a.root);rows=[]
    for mode in ['momentum','reversal']:
        for L in [1,2]:
            for stress in [False,True]:
                row,d,tr=run(m,f,s,v,mode,L,stress);rows.append(row);name=f'{mode}_{L}x_{"stress" if stress else "base"}';d.to_csv(a.out/(name+'_daily.csv'),index=False);tr.to_csv(a.out/(name+'_trades.csv'),index=False)
    pd.DataFrame(rows).to_csv(a.out/'summary.csv',index=False);print(pd.DataFrame(rows).to_string(index=False))
