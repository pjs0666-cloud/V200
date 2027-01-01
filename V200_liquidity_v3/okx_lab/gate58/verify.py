import sys,pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from study import *

def readout(name):
    with (OUT/(name+'.csv')).open() as f:return list(csv.DictReader(f))
def verify():
    assert gates(.49,.005,0,.006,False,0,0)==0
    assert gates(.51,.005,.006,.006,False,0,0)==1
    assert gates(.51,.005,0,.016,False,0,0)==1
    assert gates(.51,.005,0,.006,True,29,.01)==2
    assert gates(.51,.005,0,.006,True,30,-.01)==2
    assert gates(.51,.005,0,.006,True,30,.01)==3
    h=readout('history')
    assert len(h)==36 and all(int(x['last'])<int(x['cut']) for x in h)
    data=load();pred,hold=predictions()
    assert len(data)==58
    scores=readout('filters')
    table={(int(x['t']),x['symbol']):x for x in scores}
    assert len(table)==len(scores)
    stats=[]
    for (t,s),x in table.items():
        if t>=hour(date(2026,12,1)):continue
        i=int(x['side'])
        ret=label(data[s],t,1-2*i,4 if hold[t+4,s][i]<=0 else 8)
        stats.append((int(x['level']),float(x['prob']),ret))
    a=np.array(stats)
    for k in range(4):
        b=a[a[:,0]>=k]
        print('level, n, predicted, actual, mean net',k,len(b),b[:,1].mean(),(b[:,2]>.001).mean(),b[:,2].mean())
    tr=readout('trades')
    mm=readout('monthly')
    for r in readout('summary'):
        def same(x):return all(x[k]==r[k] for k in ['period','stress','stage'])
        l=list(filter(same,tr));m=list(filter(same,mm))
        assert len(l)==int(r['trades'])
        assert abs(sum(float(x['net']) for x in l)-float(r['net']))<1e-6
        assert abs(np.prod([1+float(x['ret']) for x in m])-1-float(r['ret']))<1e-9
        observed=estimated=0.
        for x in l:
            t=hour(date.fromisoformat(x['day']))+int(x['h'])
            s=x['symbol'];q=float(x['qty'])
            assert int(table[t,s]['level'])>=['base','profit','agreement','all'].index(r['stage'])
            for u in range(t+2,t+1+int(x['exit'])-int(x['entry'])):
                cost,o,e=funding(data[s],u,1 if q>0 else -1,r['stress']=='True')
                observed+=o*cost*abs(q);estimated+=e*cost*abs(q)
        assert abs(observed+estimated-float(r['funding']))<1e-7
        if r['stage']=='all' and r['period']=='evaluation' and r['stress']=='False':
            print('observed, estimated, best month, worst month',observed,estimated,max(float(x['ret']) for x in m),min(float(x['ret']) for x in m))
    print('PASS gates, time, coverage, duplicates, ledger, monthly compounding, funding, eligibility')
if __name__=='__main__':verify()
