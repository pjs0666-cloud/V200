import sys,pathlib,zipfile,io,re,hashlib,csv
from decimal import Decimal
from datetime import datetime,timezone
from collections import defaultdict
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT))
import keltner as kc
import stress as st
from stress import date,stamp,require,H,json,contracts,S,save
D=pathlib.Path.home()/'Downloads'
STEP=8*H
start,end=stamp(date(2023,1,1)),stamp(date(2026,12,1))
def utc(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()
def archives():
    rates={}
    inventory=[]
    for path in sorted(D.glob('*-USDT-SWAP-fundingrates-*.zip')):
        require(not path.is_symlink() and path.is_file(),'file')
        sym=path.name.split('-')[0]
        with zipfile.ZipFile(path) as z:
            entry,=z.infolist()
            require(entry.file_size<2000000 and re.fullmatch(sym+r'-USDT-SWAP-fundingrates-\d{4}-\d{2}\.csv',entry.filename),'member')
            buf=z.read(entry)
        reader=csv.DictReader(io.StringIO(buf.decode('utf-8-sig')))
        require(reader.fieldnames==['instrument_name','funding_rate','funding_time'],'schema')
        ts=[]
        repeats=0
        for row in reader:
            t=int(row['funding_time'])
            val=Decimal(row['funding_rate'])
            require(row['instrument_name']==sym+'-USDT-SWAP' and t%STEP==0 and val.is_finite() and abs(val)<.1,'bad data')
            ts.append(t)
            if (sym,t) in rates:
                repeats+=1
                require(rates[sym,t]==val,'conflicting archive')
            rates[sym,t]=val
        inventory.append(dict(file=path.name,member=entry.filename,rows=len(ts),first=utc(min(ts)),last=utc(max(ts)),
                         within_duplicates=len(ts)-len(set(ts)),repeated=repeats,
                         reverse=sum(b<a for a,b in zip(ts,ts[1:])),missing=(max(ts)-min(ts))//STEP+1-len(set(ts)),
                         csv_sha256=hashlib.sha256(buf).hexdigest()))
    save('zip_inventory.csv',inventory)
    print('files,rows,unique,duplicates',len(inventory),sum(r['rows'] for r in inventory),len(rates),sum(r['repeated'] for r in inventory))
    return rates

def main():
    z=archives()
    u,b=st.read(False)
    source={}
    report=[]
    gaps=[]
    for s in S:
        f=b[s][-1]
        missing=None
        for t in range(start,end,STEP):
            a=z.get((s,t))
            v=f.get(t)
            if a is not None and v is not None:
                require(abs(float(a)-v)<1e-12,'cross-source conflict')
            if a is not None or v is not None:
                source[s,t]=(float(a) if a is not None else v,'both' if a is not None and v is not None else 'zip' if a is not None else 'feather')
                if missing is not None:
                    gaps.append(dict(symbol=s,first=utc(missing),last=utc(t-STEP),events=(t-missing)//STEP))
                    missing=None
            elif missing is None:
                missing=t
        if missing is not None:
            gaps.append(dict(symbol=s,first=utc(missing),last=utc(end-STEP),events=(end-missing)//STEP))
        for year in range(2023,2027):
            for m in range(1,13):
                if year==2026 and m==12:
                    break
                times=range(stamp(date(year,m,1)),stamp(date(year+m//12,m%12+1,1)),STEP)
                report.append(dict(symbol=s,month=f'{year}-{m:02}',expected=len(times),zip_count=sum((s,t) in z for t in times),
                       feather_count=sum(t in f for t in times),both=sum(t in f and (s,t) in z for t in times),
                       missing=sum((s,t) not in source for t in times)))
    save('funding_coverage.csv',report)
    save('funding_gaps.csv',gaps)
    print('overlap',sum(r['both'] for r in report))
    events=[]
    def observe(period,k,s,t,notional,rate):
        observed,origin=source.get((s,t),(None,'missing'))
        events.append(dict(period=period,strategy=k,symbol=s,utc=utc(t),signed_usdt=notional,
                           prior_rate=rate,prior_cost=notional*rate,source=origin,
                           observed_rate=observed,observed_cost=None if observed is None else notional*observed))
    st.main(u,b,'control',observe)
    data=kc.load()
    spec=contracts(json.loads((ROOT.parent/'public.json').read_text())['data']['instruments?instType=SWAP'])
    with (ROOT/'kc_summary.csv').open() as file:
        ref=list(csv.DictReader(file))
    for row,(a,e) in zip(ref,[(date(2023,5,1),date(2024,1,1)),(date(2024,1,1),date(2025,1,1)),(date(2025,1,1),date(2026,12,1))]):
        require(abs(kc.simulate(data,spec,row['period'],a,e,observe)-float(row['net']))<1e-7,'KC reference')
    save('funding_events.csv',events)
    results=[]
    for p in ['dev','selection','evaluation']:
        for k in ['BASE','MWF','TREND','KC']:
            for s in ['ALL']+S:
                rows=[x for x in events if x['period']==p and x['strategy']==k and (s=='ALL' or x['symbol']==s)]
                known=[x for x in rows if x['source']!='missing']
                prior=sum(x['prior_cost'] for x in known)
                cost=sum(x['observed_cost'] for x in known)
                results.append(dict(period=p,strategy=k,symbol=s,events=len(rows),matched=len(known),missing=len(rows)-len(known),
                                    prior_matched=prior if known else None,actual_matched=cost if known else None,
                                    pnl_difference=prior-cost if known else None))
                if s=='ALL':
                    print(p,k,len(known),len(rows),round(prior,3),round(cost,3),round(prior-cost,3))
    save('funding_comparison.csv',results)
if __name__=='__main__':
    main()
