"""Reconstruct V203/V204-compatible observations from supplied CSVs, not API responses.
Run against extracted COPIES of the original bundles. Existing raw observations are never overwritten.
"""
import argparse, hashlib, json, zipfile
from pathlib import Path
import pandas as pd
import numpy as np

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def run(root, v203, v204, through, report):
    report.mkdir(parents=True,exist_ok=True)
    zpath=root/'HBAR-USDT-SWAP_5m.zip'
    rows=[]; checks=[]
    with zipfile.ZipFile(zpath) as z:
        for s in ('BTC','ETH','SOL'):
            hourpath=root/(s+'-USDT-SWAP.csv'); h=pd.read_csv(hourpath)
            h.index=pd.to_datetime(h.time,utc=True); assert h.index.is_unique
            rates=h.funding.dropna()
            source=v203/'observations'/'2026-12-25'
            raw=json.loads((source/(s+'.json')).read_text())['data']
            official=pd.Series({pd.Timestamp(int(x['fundingTime']),unit='ms',tz='UTC'):float(x['realizedRate']) for x in raw})
            common=rates.index.intersection(official.index)
            assert len(common)>=100 and np.allclose(rates.loc[common],official.loc[common],rtol=1e-9,atol=1e-12)
            p=pd.read_csv(z.open(s+'-USDT-SWAP_5m.csv'));p.index=pd.to_datetime(p.ts,unit='ms',utc=True)
            assert p.index.is_unique and p.index.is_monotonic_increasing and p.confirm.eq(1).all()
            original=pd.DataFrame(json.loads((source/(s+'5m.json')).read_text())['data']);original.index=pd.to_datetime(original[0].astype('int64'),unit='ms',utc=True)
            commonp=p.index.intersection(original.index)
            assert len(commonp)==300
            for i,col in enumerate(['open','high','low','close','contracts','base_volume','quote_volume_usdt'],1):
                assert np.allclose(p.loc[commonp,col],original.loc[commonp,i].astype(float),rtol=1e-8,atol=1e-10), (s,col)
            checks.append(dict(symbol=s,matched_5m=len(commonp),matched_funding=len(common),max_funding_error=float((rates.loc[common]-official.loc[common]).abs().max()),hourly_sha256=sha(hourpath),zip_sha256=sha(zpath)))
            for day in pd.date_range('2026-12-26',through,tz='Asia/Shanghai'):
                start=day.tz_convert('UTC'); end=start+pd.Timedelta(days=1)
                idx=pd.date_range(start-pd.Timedelta(hours=1),end-pd.Timedelta(minutes=5),freq='5min'); q=p.reindex(idx); assert len(q)==300 and not q.isna().any().any()
                # Verify OHLC against independently supplied hourly CSV, including the prior hour.
                agg=q.resample('1h').agg({'open':'first','high':'max','low':'min','close':'last'}); hv=h.reindex(agg.index)[agg.columns]; assert not hv.isna().any().any() and np.allclose(agg,hv,rtol=1e-8,atol=1e-10)
                ft=pd.date_range(start,end-pd.Timedelta(hours=8),freq='8h'); fr=rates.reindex(ft); assert len(fr)==3 and not fr.isna().any()
                candles=[[str(int(r.ts))]+[str(r[c]) for c in ['open','high','low','close','contracts','base_volume','quote_volume_usdt']]+['1'] for _,r in q.iloc[::-1].iterrows()]
                funding=[dict(instId=s+'-USDT-SWAP',fundingTime=str(int(t.timestamp()*1000)),realizedRate=str(val)) for t,val in fr.items()]
                for dest in [v203,v204]:
                    folder=dest/'observations'/str(day.date());folder.mkdir(parents=True,exist_ok=True)
                    for name,data in [(s+'5m.json',candles),(s+'.json',funding)]:
                        out=folder/name; doc={'code':'0','data':data,'provenance':'reconstructed from user-supplied CSV; not raw API response'}
                        if out.exists(): assert json.loads(out.read_text())==doc
                        else: out.write_text(json.dumps(doc))
                rows.append(dict(day_utc8=str(day.date()),symbol=s,completed_5m=288,prior_5m=12,matched_hourly=len(agg),funding_rows=3,source='user-supplied 5m zip and hourly CSV; reconstructed'))
    pd.DataFrame(checks).to_csv(report/'source_overlap.csv',index=False)
    pd.DataFrame(rows).to_csv(report/'reconstruction.csv',index=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--v203',type=Path,required=True);p.add_argument('--v204',type=Path,required=True);p.add_argument('--through',default='2026-12-30');p.add_argument('--report',type=Path,required=True);a=p.parse_args();run(a.root,a.v203,a.v204,a.through,a.report)
