import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from engine import *
import pyarrow.feather as ft
import csv
from datetime import date,timedelta
D=Path(r'~\OKX_V160\user_data\data\okx\futures').expanduser()
def ms(d):
    return (d-date(1970,1,1)).days*24*H
origin=ms(date(2023,1,1))
actual=ms(date(2026,9,23))
spec=contracts(json.loads(Path('public.json').read_text())['data']['instruments?instType=SWAP'])
data={}
for s in S:
    def read(k):
        a=ft.read_table(D/(s+'_USDT_USDT-1h-'+k+'.feather'))
        t=a[0].cast('int64').to_pylist()
        if k=='funding_rate':
            require(t==list(range(t[0],t[-1]+1,8*H)),'funding gap')
            return dict(zip(t,a[1].to_pylist()))
        require(t==list(range(origin,t[-1]+1,H)),'gap')
        return [a[k].to_pylist() for k in ['open','high','low','close']]
    data[s]=(read('futures')[3],read('mark'),read('funding_rate'))

def simulate(label,start,end,proxy,source=data):
    a=initial()
    d=start
    rows=[]
    while d<end:
        base=a['cash']
        for h in range(24):
            if a['stop']:
                break
            t=ms(d)+h*H
            i=(t-origin)//H
            bar={}
            for s,(x,(o,hi,lo,c),f) in source.items():
                r=0.
                if h%8==0:
                    if t>=actual:
                        r=f[t]
                    elif s in a['pos']:
                        r=math.copysign(proxy,a['pos'][s][0])
                bar[s]=(x[i-25:i],x[i],lo[i],hi[i],c[i],o[i],r)
            step(a,t,bar,spec)
        rows.append([str(d),a['cash'],a['cash']/base-1,int(a['cash']>=base*1.05),a['dd'],a['lev'] if a['last']>=ms(d) else 0,a['stop']])
        d+=timedelta(days=1)
    if label is None:
        return rows
    with open(label+'.csv','w',newline='') as f:
        w=csv.writer(f)
        w.writerow('date equity ret hit running_mdd entry_leverage stopped'.split())
        w.writerows(rows)
    print(label,len(rows),round(a['cash']-10000,2),sum(r[3] for r in rows),round(a['dd']*100,3),round(a['fees'],2),round(a['fund'],3),next((r[0] for r in rows if r[-1]),'-'))
    return rows
if __name__=='__main__':
    start=date(2026,9,23)
    full=simulate(None,start,date(2026,12,1),0.)
    for days in (1,7,19,31,47):
        end=start+timedelta(days=days)
        n=(ms(end)-origin)//H
        cut={s:(x[:n],[y[:n] for y in m],{k:v for k,v in f.items() if k<ms(end)})
             for s,(x,m,f) in data.items()}
        require(simulate(None,start,end,0.,cut)==full[:days],'prefix mismatch')
    print('5 prefix comparisons passed')
    with open('periods.csv','w',newline='') as f:
        w=csv.writer(f)
        w.writerow('period net hits mdd stopped'.split())
        for year in range(2023,2027):
            for m in range(1,13):
                if year==2026 and m==12:
                    break
                start=date(year,m,3 if (year,m)==(2023,1) else 1)
                end=date(year+m//12,m%12+1,1)
                name=f'{year}-{m:02}'
                rows=simulate(name,start,end,.0001)
                w.writerow([name,rows[-1][1]-10000,sum(r[3] for r in rows),rows[-1][4],rows[-1][-1]])
    simulate('continuous',date(2024,1,1),date(2026,12,1),.0001)
    simulate('observed',date(2026,9,23),date(2026,12,1),0.)
    simulate('double_cost',date(2024,1,1),date(2026,12,1),.0002)
