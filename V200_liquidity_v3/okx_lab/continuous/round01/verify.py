import sys,pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from run import *
def readfile(p):
    with (HERE/p).open() as f:return list(csv.DictReader(f))
a=readfile('trades.csv');b=readfile('faults.csv')
assert len(b)==2*len(a) and all(x['halt']=='True' and x['closed']=='False' for x in b)
for z in readfile('summary.csv'):
    l=[x for x in a if all(x[k]==z[k] for k in ['period','stress','model'])]
    assert len(l)==int(z['trades']) and abs(sum(float(x['net']) for x in l)-float(z['net']))<1e-6
for k in ['prior','defensive']:
    assert all(int(x['last'])<int(x['cut']) for x in readfile(k+'/folds.csv'))
x=np.full((8,5),10000.)
data={s:(0,x,None,None,None,None,(1,.001,.001,.01,100,100,1e6),0) for s in 'AB'}
c=[(.01,'A',1,.01,'pair'),(.01,'B',-1,.01,'pair')]
def plan():return orders(data,c,5,10000,.0005,{(5,s):100 for s in 'AB'})
p=plan()
x[5:]*=12
assert p and p==plan()
print('PASS',len(a),'legs',len(b),'faults, time, accounting, sizing')
