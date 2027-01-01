from pathlib import Path
import csv
import pyarrow.feather as ft
import numpy as np
from datetime import datetime,timezone
D=Path(r'~\OKX_V160\user_data\data\okx\futures').expanduser()
def iso(t):
    return datetime.fromtimestamp(int(t)/1000,timezone.utc).isoformat()
with open('inventory.csv','w',newline='') as f:
    w=csv.writer(f)
    w.writerow('symbol kind rows start last gaps duplicate reverse invalid null_volume zero_volume overlap schema'.split())
    for p in sorted(D.glob('*_USDT_USDT-*.feather')):
        sym,k=p.stem.split('_USDT_USDT-')
        a=ft.read_table(p)
        t=a[0].cast('int64').to_numpy()
        diff=np.diff(t)
        step={'5m':300000,'15m':900000,'1h':3600000}[k.split('-')[0]]
        funding=k.endswith('rate')
        v=a[-1].to_numpy()
        bad=(~np.isfinite(v)) if funding else np.zeros(len(t),bool)
        if not funding:
            o,h,l,c=[a[x].to_numpy() for x in ['open','high','low','close']]
            bad=(~np.isfinite(o+h+l+c))|(l<=0)|(l>np.minimum(o,c))|(h<np.maximum(o,c))
            if k.endswith('futures'):
                bad |= (~np.isfinite(v))|(v<0)
        w.writerow([sym,k,len(t),iso(t.min()),iso(t.max()),'event' if funding else np.maximum(diff//step-1,0).sum(),
                    len(t)-len(np.unique(t)),(diff<0).sum(),(bad|(t%step!=0)).sum(),a[-1].null_count,(v==0).sum(),
                    ((t>=1796125200000)&(t<1798717200000)).sum(),str(a[0].type)+' '+','.join(a.column_names)])
