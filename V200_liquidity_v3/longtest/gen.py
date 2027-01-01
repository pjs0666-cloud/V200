from pathlib import Path
p=Path('longtest/bars.py').read_text()
p=p[:p.index('a=requests')] +p[p.index('out={}'):];p=p.replace("g=f.resample", "g=f.resample").replace("bar=4H","bar=1H").replace("time.sleep(.115)","time.sleep(.15)").replace("g.index.min()","f.index.min()")
p=p[:p.index(" out[s]=")]+"""
 e=pd.DataFrame(rows,columns=['date','open','high','low','close','volume','z']).drop(columns='z')
 e.date=pd.to_datetime(e.date)
 h=pd.concat([f[f.index<'2026-12-24'],e.set_index('date')]).sort_index()
 h=h[~h.index.duplicated()]
 h.to_csv(R/(s+'.csv'))
 h.index+=pd.Timedelta(hours=9)
 g=h.resample('4h').agg(dict(open='first',high='max',low='min',close='last',volume='sum'))
 g=g[h.resample('4h').size()==4]
 out[s]={'4h':[[str(x),*y,0] for x,*y in g.itertuples(name=None)]}
 print(s,len(g),flush=True)
(R/'kst.txt').write_text('const PRICES='+json.dumps(out))
"""
Path('longtest/kst.py').write_text(p)
