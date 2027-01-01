import csv,sys,pathlib,json,zipfile,io,re,hashlib,math
from decimal import Decimal as D
from datetime import datetime,timezone,date
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT))
import multi as m
import channel as kc
from multi import stamp,require,save,H,S,contracts
STEP=8*H
A,B=stamp(date(2023,1,1)),stamp(date(2026,12,1))
def iso(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()
def readcsv(p):
    with p.open() as f:
        return list(csv.DictReader(f))
def add(d,t,x):
    require(t%STEP==0 and x.is_finite() and abs(x)<D('.1'),'invalid event')
    require(t not in d or d[t]==x,'conflict')
    d[t]=x

def archives():
    home=pathlib.Path.home()
    inventory=[]
    pools=[]
    for name,folder in [('Downloads',home/'Downloads'),('OKX_AI',home/'OKX_AI'/'OKX_AI')]:
        pool={}
        for p in sorted(folder.glob('BTC-USDT-SWAP-fundingrates-*.zip')):
            require(p.is_file() and not p.is_symlink(),'path')
            with zipfile.ZipFile(p) as z:
                entry,=z.infolist()
                require(entry.file_size<2000000 and re.fullmatch(r'BTC-USDT-SWAP-fundingrates-\d{4}-\d{2}\.csv',entry.filename),'member')
                buf=z.read(entry)
            r=csv.DictReader(io.StringIO(buf.decode('utf-8-sig')))
            require(r.fieldnames==['instrument_name','funding_rate','funding_time'],'schema')
            times=[]
            n=len(pool)
            for row in r:
                require(row['instrument_name']=='BTC-USDT-SWAP','instrument')
                t=int(row['funding_time'])
                add(pool,t,D(row['funding_rate']))
                times.append(t)
            require(times,'empty')
            inventory.append(dict(source=name,file=p.name,member=entry.filename,rows=len(times),
                first=iso(min(times)),last=iso(max(times)),repeated=len(times)+n-len(pool),
                within_duplicate=len(times)-len(set(times)),reverse=sum(x>y for x,y in zip(times,times[1:])),
                missing=(max(times)-min(times))//STEP+1-len(set(times)),sha256=hashlib.sha256(buf).hexdigest()))
        pools.append(pool)
        print(name,len([x for x in inventory if x['source']==name]),sum(x['rows'] for x in inventory if x['source']==name),len(pool),iso(min(pool)),iso(max(pool)))
    save('inventory.csv',inventory)
    return pools

def coverage(b):
    down,local=archives()
    both=down.keys()&local.keys()
    require(all(down[t]==local[t] for t in both),'ZIP disagreement')
    print('ZIP common, additions',len(both),len(local.keys()-down.keys()))
    merged={**down,**local}
    rates={}
    source={}
    detail=[]
    gaps=[]
    for s in S:
        f=b[s][-1]
        z=merged if s=='BTC' else {}
        for t in f.keys()&z.keys():
            require(abs(float(z[t])-f[t])<1e-12,'Feather disagreement')
        missing=None
        for t in range(A,B,STEP):
            origins=[]
            if s=='BTC':
                if t in down: origins.append('Downloads')
                if t in local: origins.append('OKX_AI')
            if t in f: origins.append('Feather')
            if origins:
                rates[s,t]=float(z[t]) if t in z else f[t]
                source[s,t]='+'.join(origins)
                if missing is not None:
                    gaps.append(dict(symbol=s,first=iso(missing),last=iso(t-STEP),events=(t-missing)//STEP))
                    missing=None
            elif missing is None:
                missing=t
            detail.append(dict(symbol=s,time=iso(t),rate=rates.get((s,t)),source=source.get((s,t),'missing')))
        if missing is not None:
            gaps.append(dict(symbol=s,first=iso(missing),last=iso(B-STEP),events=(B-missing)//STEP))
        print(s,'overlap',len(z.keys()&f.keys()),'known',sum((s,t) in rates for t in range(A,B,STEP)),'of',(B-A)//STEP)
    save('coverage.csv',detail)
    monthly={}
    for row in detail:
        key=(row['symbol'],row['time'][:7])
        entry=monthly.setdefault(key,dict(symbol=key[0],month=key[1],expected=0,Downloads=0,OKX_AI=0,Feather=0,known=0,missing=0))
        entry['expected']+=1
        for origin in ('Downloads','OKX_AI','Feather'):
            entry[origin]+=int(origin in row['source'])
        entry['missing' if row['rate'] is None else 'known']+=1
    save('monthly_coverage.csv',list(monthly.values()))
    save('gaps.csv',gaps)
    return rates,source

def compare(events,rates,source):
    matched=[]
    for x in events:
        t=int(datetime.fromisoformat(x['utc']).timestamp()*1000)
        key=x['symbol'],t
        val=rates.get(key)
        if x['observed_rate']:
            require(val is not None and abs(val-float(x['observed_rate']))<1e-12,'old observation')
        matched.append(dict(period=x['period'],strategy=x['strategy'],symbol=x['symbol'],utc=x['utc'],
             signed_usdt=x['signed_usdt'],prior_cost=float(x['prior_cost']),source=source.get(key,'missing'),
             rate=val,actual_cost=None if val is None else float(x['signed_usdt'])*val,added=int(val is not None and not x['observed_rate'])))
    save('fixed_events.csv',matched)
    results=[]
    for period in ('dev','selection','evaluation'):
        for strategy in ('BASE','MWF','TREND','KC'):
            for s in ['ALL']+S:
                rows=[x for x in matched if x['period']==period and x['strategy']==strategy and (s=='ALL' or s==x['symbol'])]
                ok=[x for x in rows if x['rate'] is not None]
                prior=sum(x['prior_cost'] for x in ok)
                cost=sum(x['actual_cost'] for x in ok)
                results.append(dict(period=period,strategy=strategy,symbol=s,events=len(rows),matched=len(ok),
                      added=sum(x['added'] for x in ok),missing=len(rows)-len(ok),prior=prior if ok else None,
                      observed=cost if ok else None,pnl_change=prior-cost if ok else None))
                if period=='evaluation' and s=='ALL':
                    print('fixed',strategy,len(ok),len(rows),round(prior,4),round(cost,4),round(prior-cost,4))
    save('fixed.csv',results)

def main():
    u,b=m.read(False)
    rates,source=coverage(b)
    previous=ROOT.parents[1]/'execution'
    compare(readcsv(previous/'funding_events.csv'),rates,source)
    data=kc.load()
    spec=contracts(json.loads((ROOT.parents[1]/'public.json').read_text())['data']['instruments?instType=SWAP'])
    combined=[]
    for name,inputs in [('control',None),('mixed',rates)]:
        events=[]
        def record(period,strategy,s,t,value,rate):
            known=inputs is not None and (s,t) in inputs
            origin=source[s,t] if known else ('Feather' if t>=stamp(date(2026,9,23)) else 'assumption')
            events.append(dict(period=period,strategy=strategy,symbol=s,time=iso(t),source=origin,
                               notional=value,rate=rate,cost=value*rate))
        runs=m.main(u,b,name,record,inputs)
        months=[]
        for label,start,end in [('dev',date(2023,5,1),date(2024,1,1)),('selection',date(2024,1,1),date(2025,1,1)),('evaluation',date(2025,1,1),date(2026,12,1))]:
            row,monthly=kc.simulate(data,spec,label,start,end,record,inputs)
            if name=='control':
                ref=next(x for x in readcsv(previous/'kc_summary.csv') if x['period']==label)
                require(abs(row[1]-float(ref['net']))<1e-7,'KC control')
            runs.append(dict(period=label,strategy='KC',net=row[1],ret=row[1]/10000,mdd=row[2],
                             roundtrips=row[3],fees=row[5],funding_cost=row[6],hits=row[7],stop=row[9]))
            months.extend(dict(period=label,month=k,hits=v) for k,v in monthly.items())
        save(name+'_kc_monthly.csv',months)
        save(name+'_events.csv',events)
        for r in runs:
            held=[x for x in events if x['period']==r['period'] and x['strategy']==r['strategy']]
            require(abs(sum(x['cost'] for x in held)-r['funding_cost'])<1e-6,'funding sum')
            assumed=sum(x['source']=='assumption' for x in held)
            combined.append(dict(run=name,**r,observed=len(held)-assumed,assumed=assumed))
            if r['period']=='evaluation':
                print(name,r['strategy'],round(r['net'],2),round(r['mdd']*100,2),r['roundtrips'],r['hits'],r['stop'],len(held)-assumed,assumed)
    save('rerun.csv',combined)
if __name__=='__main__':
    main()
