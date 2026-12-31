from pathlib import Path
import argparse
import numpy as np
import pandas as pd

P=argparse.ArgumentParser(); P.add_argument('--data',type=Path,default=Path('/mnt/data')); P.add_argument('--out',type=Path,default=Path(__file__).parent); a=P.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
SYMS='BTC ETH SOL DOGE XRP PEPE NEAR STRK'.split()
frames={}; audit=[]
for s in SYMS:
 d=pd.read_csv(a.data/f'{s}-USDT-SWAP.csv'); d.index=pd.to_datetime(d.pop('time'),utc=True).dt.tz_convert('Asia/Seoul'); assert d.index.is_unique and d.index.is_monotonic_increasing and (d.index.to_series().diff().dropna()==pd.Timedelta(hours=1)).all(); assert (d[['open','high','low','close']]>0).all().all(); assert (d.high>=d[['open','close','low']].max(axis=1)).all() and (d.low<=d[['open','close','high']].min(axis=1)).all(); frames[s]=d; audit.append(dict(symbol=s,hours=len(d),funding_records=d.funding.count(),first=str(d.index[0]),last=str(d.index[-1]),funding_start=str(d.funding.first_valid_index())))
pd.DataFrame(audit).to_csv(a.out/'data_audit.csv',index=False)
O=pd.DataFrame({s:d.open for s,d in frames.items()}); C=pd.DataFrame({s:d.close for s,d in frames.items()}); F=pd.DataFrame({s:d.funding for s,d in frames.items()}); assert O.notna().all().all(); idx=O.index; op=O.to_numpy(); fr=F.to_numpy(); known_start=[F[s].first_valid_index() for s in SYMS]; known_end=[F[s].last_valid_index() for s in SYMS]
# At each hourly open only previous closed candle is used. 7d warm-up means earliest available test day is Jan 5 2025.
prev=C.shift(1); r7=(prev/prev.shift(168)-1); r1=(prev/prev.shift(24)-1); valid=r7.notna().all(axis=1); score=r7.to_numpy(); one=r1.to_numpy();
# Daily realized volatility from prior closed hourly bars only. Floor avoids near-zero weights.
vol=(np.log(prev).diff().rolling(168).std()*np.sqrt(24)).clip(lower=.01).to_numpy(); slow=(prev/prev.shift(336)-1).to_numpy();

def run(mode,year,cost,band,interval):
 start=pd.Timestamp(f'{year}-01-01',tz='Asia/Seoul'); end=min(pd.Timestamp(f'{year+1}-01-01',tz='Asia/Seoul'),idx[-1].normalize()); ids=np.flatnonzero((idx>=start)&(idx<=end)&valid); ids=ids[ids>=np.flatnonzero(valid)[0]]; ids=ids[ids>=next(i for i in ids if idx[i].hour==0 and np.isfinite(slow[i]).all())];
 eq=100.; qty=np.zeros(len(SYMS)); p0=op[ids[0]]; prev_equity=100.; daily=[]; hourly=[]; fee_total=fund_total=0.; orders=0; maxpos=0; gross_pnl=0.; maxgross=0.; first=idx[ids[0]]
 for j,i in enumerate(ids):
  t=idx[i]; p=op[i]; notion=qty*p; pnl=float(qty@(p-p0)); eq+=pnl; gross_pnl+=pnl
  # Funding observed at its recorded timestamp; before/after coverage an adverse hourly reserve is charged (3bp per 8h, STRK per 4h). Within observed coverage missing rows are assumed no event, not independently verified.
  rates=fr[i]; known=np.array([known_start[k]<=t<=known_end[k] for k in range(len(SYMS))]); reserve=np.array([.0003/(4 if s=='STRK' else 8) for s in SYMS]); funding=float(np.dot(notion,np.nan_to_num(rates,nan=0.))+np.dot(np.abs(notion),reserve*(~known & ~np.isfinite(rates)))); eq-=funding; fund_total+=funding
  if t.hour==0:
   if j>0 and t!=first: daily.append(dict(date=str((t-pd.Timedelta(days=1)).date()),equity=eq,return_pct=100*(eq/prev_equity-1))); prev_equity=eq
   if (t.date()-first.date()).days%interval==0 or i==ids[-1]:
    w=np.zeros(len(SYMS));
    if i!=ids[-1]:
     longs=np.flatnonzero((score[i]>0)&(one[i]>0)); shorts=np.flatnonzero((score[i]<0)&(one[i]<0)); longs=longs[np.argsort(-score[i,longs])][:3]; shorts=shorts[np.argsort(score[i,shorts])][:3]
     if mode=='retention':
      # Keep existing positions while the 7-day trend retains its direction.
      # Only new entries require both 7-day and 1-day confirmation.
      # At most three symbols per side; fill vacant slots by ranking.
      kept_long=np.flatnonzero((qty>0)&(score[i]>0))
      kept_short=np.flatnonzero((qty<0)&(score[i]<0))
      candidates_long=np.flatnonzero((score[i]>0)&(one[i]>0)&(~np.isin(np.arange(len(SYMS)),kept_long)))
      candidates_short=np.flatnonzero((score[i]<0)&(one[i]<0)&(~np.isin(np.arange(len(SYMS)),kept_short)))
      longs=np.concatenate([kept_long,candidates_long[np.argsort(-score[i,candidates_long])][:max(0,3-len(kept_long))]])
      shorts=np.concatenate([kept_short,candidates_short[np.argsort(score[i,candidates_short])][:max(0,3-len(kept_short))]])
      assert len(longs)<=3 and len(shorts)<=3 and not np.intersect1d(longs,shorts).size
      w[longs]=.4/3; w[shorts]=-.4/3
     elif mode in ('vol_weighted','vol_confirmed'):
      # Preserve the original side budget per selected position; do not lever up.
      if mode=='vol_confirmed':
       longs=longs[slow[i,longs]>0]; shorts=shorts[slow[i,shorts]<0]
      for group,sign in [(longs,1),(shorts,-1)]:
       if len(group):
        inv=1/vol[i,group]; budget=.4*len(group)/3
        w[group]=sign*budget*(.5/len(group)+.5*inv/inv.sum())
     elif mode=='trend_long': w[longs]=.8/3
     elif mode=='trend_both': w[longs]=.4/3; w[shorts]=-.4/3
     elif mode=='btc_trend' and score[i,0]>0 and one[i,0]>0: w[0]=.8
    # New target quantities sized on pre-cost equity, max 80% gross. No margin borrowing, no real execution.
    target=eq*w
    # Keep existing same-direction positions if the resize is smaller than band*equity.
    # New entries, exits and reversals are always executed. Revert to original target
    # if retaining small deviations would exceed the original 80% gross target.
    retain=(w*notion>0)&(np.abs(target-notion)<band*eq)
    candidate=np.where(retain,notion,target)
    if np.abs(candidate).sum() <= .8*eq+1e-9: target=candidate
    delta=target-notion; fee=float(np.abs(delta).sum()*cost); orders+=int((np.abs(delta)>1e-10).sum()); eq-=fee; fee_total+=fee; qty=target/p; maxpos=max(maxpos,int(np.count_nonzero(qty))); maxgross=max(maxgross,float(np.abs(target).sum()/eq));
    if i==ids[-1]:
     # Assign final closing fee to last completed day.
     if daily: daily[-1]['equity']=eq; prior=100. if len(daily)==1 else daily[-2]['equity']; daily[-1]['return_pct']=100*(eq/prior-1)
  hourly.append((t,eq)); p0=p
 d=pd.DataFrame(daily); e=pd.DataFrame(hourly,columns=['time','equity']); r=d.return_pct; assert abs(eq-100-(gross_pnl-fee_total-fund_total))<1e-7; assert abs((1+r/100).prod()*100-eq)<1e-7
 m=d.assign(month=d.date.str[:7],hit=r>=5).groupby('month').agg(days=('date','size'),hit5=('hit','sum'),return_pct=('return_pct',lambda x:100*((1+x/100).prod()-1))).reset_index(); m['complete']=m.apply(lambda x:x.days==pd.Period(x.month).days_in_month,axis=1); m.insert(0,'year',year); m.insert(0,'cost_per_side',cost); m.insert(0,'strategy',mode); m.insert(0,'resize_band',band); m.insert(0,'rebalance_days',interval)
 d.to_csv(a.out/f'{mode}_{year}_{cost}_{band}_{interval}d_daily.csv',index=False)
 return dict(rebalance_days=interval,resize_band=band,strategy=mode,year=year,cost_per_side=cost,start=str(first),end=str(idx[ids[-1]]),days=len(d),return_pct=eq-100,hit5=int((r>=5).sum()),complete_months=int(m.complete.sum()),months_hit15=int(((m.hit5>=15)&m.complete).sum()),max_complete_month_hit5=int(m.loc[m.complete,'hit5'].max()),mdd_pct=100*(1-(e.equity/e.equity.cummax()).min()),loss_days=int((r<0).sum()),worst_day_pct=r.min(),best_day_pct=r.max(),orders=orders,max_positions=maxpos,max_entry_gross=maxgross,gross_pnl=gross_pnl,fees=fee_total,funding=fund_total),m
rows=[]; ms=[]
for mode in ['trend_both','retention']:
 for y in [2025,2026]:
  for cost in [.0007,.0015]:
   s,m=run(mode,y,cost,.06,1); rows.append(s); ms.append(m)
pd.DataFrame(rows).to_csv(a.out/'summary.csv',index=False); pd.concat(ms).to_csv(a.out/'monthly.csv',index=False)
print(pd.DataFrame(rows)[['strategy','year','cost_per_side','return_pct','hit5','max_complete_month_hit5','mdd_pct','orders','gross_pnl','fees','funding']].round(3).to_string(index=False))
