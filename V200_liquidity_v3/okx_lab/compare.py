import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from engine import *
import csv,pyarrow.feather as ft
import numpy as np
D=Path(r'~\OKX_V160\user_data\data\okx\futures').expanduser()
with open('overlap.csv','w',newline='') as f:
    w=csv.writer(f)
    w.writerow('symbol common5m first_ms last_ms different_ohlc different_base_volume independent_hours mismatch_5m_1h mismatch_15m_1h'.split())
    for s in S:
        def read(k):
            a=ft.read_table(D/(s+'_USDT_USDT-'+k+'-futures.feather'))
            return a[0].cast('int64').to_numpy(),np.column_stack([a[i].to_numpy() for i in range(1,6)])
        t,x=read('5m')
        with open('../market_data/'+s+'-USDT-SWAP_5m.csv') as g:
            a=np.array([[float(r[k]) for k in 'ts open high low close base_volume'.split()] for r in csv.DictReader(g)])
        z,i,j=np.intersect1d(t,a[:,0],return_indices=True)
        diff=~np.isclose(x[i],a[j,1:],rtol=1e-9,atol=1e-12)
        u,y=read('1h')
        n=int((u<1796083200000).sum())
        def count(v,k):
            b=v[:n*k].reshape(n,k,5)
            a=np.column_stack([b[:,0,0],b[:,:,1].max(1),b[:,:,2].min(1),b[:,-1,3]])
            return np.any(a!=y[:n,:4],axis=1).sum()
        w.writerow([s,len(z),int(z[0]),int(z[-1]),diff[:,:4].any(1).sum(),diff[:,4].sum(),n,count(x,12),count(read('15m')[1],4)])
