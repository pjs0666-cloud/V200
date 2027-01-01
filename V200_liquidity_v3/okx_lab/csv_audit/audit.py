from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal as D
import json,csv,io,hashlib,re
from collections import defaultdict
import pyarrow.feather as ft

R=Path(__file__).resolve().parent
home=Path.home()
folders=['OKX_Data_Collector_V2/OKX_DATA_V2','OKX_Data_Collector_V3/OKX_DATA_V3',
         'OKX_Multi_Exchange_Data_Collector_V4/OKX_DATA_V4_EXTRA','OKX_Public_Data_Downloader/OKX_DATA']
STEP=28800000
def ms(d):
    return int(datetime.fromisoformat(d+'T00:00:00+00:00').timestamp()*1000)
def iso(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()
def save(name,rows):
    with (R/name).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def check(ok):
    if not ok:
        raise ValueError('schema or timestamp')
def rate(v):
    x=D(str(v))
    check(x.is_finite() and abs(x)<D('0.1'))
    return x
def compare(x,y):
    return abs(x-y)<=D('1e-12')
def main():
    raw=json.loads((R.parent/'public.json').read_text())['data']
    inventory=[]
    summary=[]
    detail=[]
    for s in ['BTC','ETH','SOL']:
        inst=s+'-USDT-SWAP'
        table=ft.read_table(home/'OKX_V160/user_data/data/okx/futures'/(s+'_USDT_USDT-1h-funding_rate.feather'))
        check(str(table[0].type)=='timestamp[ms, tz=UTC]')
        ftimes=table[0].cast('int64').to_pylist()
        feather=dict(zip(ftimes,map(rate,table['funding_rate'].to_pylist())))
        check(ftimes==list(range(min(ftimes),max(ftimes)+1,STEP)))
        old=raw['funding-rate-history?instId='+inst+'&limit=400']
        public={int(x['fundingTime']):rate(x['realizedRate']) for x in old if x['instId']==inst}
        check(len(old)==len(public))
        grouped=defaultdict(list)
        for folder in folders:
            for p in sorted((home/'Downloads'/folder/'funding'/(s+'-USDT')).glob(inst+'-funding-*.csv')):
                check(not p.is_symlink() and re.fullmatch(inst+r'-funding-\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}\.csv',p.name))
                buf=p.read_bytes()
                reader=csv.DictReader(io.StringIO(buf.decode('utf-8-sig')))
                check(reader.fieldnames=='instId instType fundingTime fundingRate realizedRate formulaType method'.split())
                rows=[]
                for item in reader:
                    t=int(item['fundingTime'])
                    check(t%STEP==0 and item['instId']==inst and item['instType']=='SWAP')
                    fr=rate(item['fundingRate'])
                    rr=rate(item['realizedRate']) if item['realizedRate'] else None
                    rows.append((t,fr,rr))
                    grouped[t].append((folder.split('/')[0],fr,rr))
                times=[r[0] for r in rows]
                inventory.append(dict(symbol=s,path=str(p.relative_to(home/'Downloads')),sha256=hashlib.sha256(buf).hexdigest(),
                    rows=len(rows),first=iso(min(times)),last=iso(max(times)),duplicates=len(times)-len(set(times)),
                    reverse=sum(x>y for x,y in zip(times,times[1:])),missing=(max(times)-min(times))//STEP+1-len(set(times)),
                    empty_realized=sum(x[2] is None for x in rows),rate_diff=sum(fr!=rr for _,fr,rr in rows if rr is not None),
                    feather_overlap=sum(t in feather for t,_,_ in rows),fundingRate_vs_feather=sum(t in feather and not compare(fr,feather[t]) for t,fr,rr in rows),
                    realizedRate_vs_feather=sum(t in feather and rr is not None and not compare(rr,feather[t]) for t,fr,rr in rows),
                    public_overlap=sum(t in public for t,_,_ in rows),
                    realizedRate_vs_public=sum(t in public and rr is not None and not compare(rr,public[t]) for t,fr,rr in rows)))
        clean={}
        conflicts=set()
        for t,items in grouped.items():
            vals={x[2] for x in items if x[2] is not None}
            if len(vals)>1 or len({x[1] for x in items})>1:
                conflicts.add(t)
            elif len(vals)==1:
                v=next(iter(vals))
                if any(t in ref and not compare(ref[t],v) for ref in (feather,public)):
                    conflicts.add(t)
                else:
                    clean[t]=v
        past=set(range(ms('2023-01-01'),ms('2026-12-01'),STEP))
        dec=set(range(ms('2026-12-03'),ms('2026-12-31'),STEP))
        for t in sorted(set(grouped)|dec):
            items=grouped.get(t,[])
            detail.append(dict(symbol=s,utc=iso(t),files='|'.join(x[0] for x in items),rows=len(items),
                fundingRate='|'.join(sorted({str(x[1]) for x in items})),realizedRate=clean.get(t),
                feather=feather.get(t),replay_snapshot=public.get(t),conflict=t in conflicts,replay=t in dec))
        r=dict(symbol=s,rows=sum(map(len,grouped.values())),unique=len(grouped),extra_rows=sum(len(v)-1 for v in grouped.values()),
               conflicts=len(conflicts),first=iso(min(grouped)),last=iso(max(grouped)),
               internal_gaps=(max(grouped)-min(grouped))//STEP+1-len(grouped),
               feather_overlap=len(grouped.keys()&feather.keys()),beyond_feather=len(clean.keys()-feather.keys()),
               historic_new=len((past&clean.keys())-feather.keys()),public_overlap=len(grouped.keys()&public.keys()),
               replay_expected=len(dec),replay_csv=len(dec&clean.keys()),replay_feather=len(dec&feather.keys()),
               replay_add_vs_feather=len((dec&clean.keys())-feather.keys()),replay_new=len((dec&clean.keys())-public.keys()),
               replay_missing_csv=len(dec-clean.keys()),replay_missing_public=len(dec-public.keys()))
        summary.append(r)
        print(s,list(r.values())[1:])
    save('files.csv',inventory)
    save('summary.csv',summary)
    save('timestamps.csv',detail)
if __name__=='__main__':
    main()
