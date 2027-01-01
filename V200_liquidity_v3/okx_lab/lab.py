import csv, json, math, sys, statistics, hashlib
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
MD = ROOT.parent/'market_data'
START, STEP, N = 1796125200000, 300000, 8640
DAY = 86400000
SYMS = [s+'-USDT-SWAP' for s in 'BTC ETH SOL XRP DOGE ADA'.split()]

def check(ok, msg):
    if not ok:
        raise ValueError('HALT '+str(msg))

def day(t):
    return datetime.fromtimestamp(t/1000, timezone.utc).date().isoformat()

def bars(path):
    rows = []
    with path.open(encoding='utf-8-sig') as f:
        for i,r in enumerate(csv.DictReader(f)):
            o,h,l,c,v,b,q = map(float,[r[k] for k in
                'open high low close contracts base_volume quote_volume_usdt'.split()])
            check(int(r['ts']) == START+i*STEP and r['confirm']=='1'
                  and math.isfinite(o+h+l+c+v+b+q) and min(v,b,q)>=0
                  and 0<l<=min(o,c)<=max(o,c)<=h,(path.name,i))
            rows.append((o,h,l,c,q))
    check(len(rows)==N,path.name)
    return rows

def audit():
    files = sorted(MD.glob('*-USDT-SWAP_5m.csv'))
    check(len(files)==100,'file count')
    for p in files:
        try:
            a=bars(p)
            print(p.name,len(a),sum(x[4]==0 for x in a),hashlib.sha256(p.read_bytes()).hexdigest())
        except ValueError as e:
            print(e)
            raise

def load():
    raw=json.loads((ROOT/'public.json').read_text())['data']
    meta={x['instId']:x for x in raw['instruments?instType=SWAP']}
    B,M,F={},{},{}
    for s in SYMS:
        B[s]=bars(MD/(s+'_5m.csv'))
        x=meta[s]
        check(x['ctType']=='linear' and x['settleCcy']=='USDT' and x['ctValCcy']==s.split('-')[0]
              and x['state']=='live' and int(x['listTime'])<=START,s)
        M[s]=tuple(float(x[k]) for k in 'ctVal lotSz minSz tickSz maxMktSz'.split())
        check(all(math.isfinite(v) and v>0 for v in M[s]),s)
        F[s]={int(y['fundingTime']):float(y['realizedRate']) for y in
              raw['funding-rate-history?instId='+s+'&limit=400'] if y['instId']==s}
        required=set(range(START+DAY//3-START%(DAY//3),START+STEP*N,DAY//3))
        check({t for t in F[s] if START<=t<START+STEP*N}==required
              and all(abs(v)<.1 for v in F[s].values()),s)
    return B,M,F

def signal(B,i):
    # Reserve one complete bar for latency.
    scores={}
    for s,a in B.items():
        w=a[i-290:i-1]
        check(len(w)==289,'warmup')
        vol=statistics.pstdev(y[3]/x[3]-1 for x,y in zip(w,w[1:]))
        if vol and min(x[4] for x in w[-12:])>0:
            scores[s]=((w[-1][3]/w[0][3]-1)/vol,1/vol)
    order=sorted(scores,key=lambda s:scores[s][0])
    if len(order)<4:
        return {}
    weights={}
    for pair,d in [(order[:2],-1),(order[-2:],1)]:
        for s in pair:
            weights[s]=d*min(.30,.5*scores[s][1]/sum(scores[k][1] for k in pair))
    return weights

def fill(p,d,tick,slip):
    return (math.ceil if d>0 else math.floor)(p*(1+math.copysign(slip,d))/tick)*tick

def run(inputs,start,end,slip=.0003,paper=False):
    B,M,F=inputs
    cash=peak=10000.
    fee=.0005
    pos={}
    daily=[]
    ledger=[]
    fees=funding=dd=stress=0.
    halted=False
    for i in range(start,end):
        t=START+i*STEP
        if t%DAY==0:
            base=cash
            locked=False
        for s,(qty,entry) in pos.items():
            cost=qty*B[s][i][0]*F[s].get(t,0)
            funding+=cost
            cash-=cost

        def close_all(column,reason):
            nonlocal cash,fees
            for s,(qty,entry) in pos.items():
                p=fill(B[s][i][column if column>=0 else (2 if qty>0 else 1)],-qty,M[s][3],slip)
                charge=abs(qty)*p*fee
                fees+=charge
                cash+=qty*(p-entry)-charge
                ledger.append([t,reason,s,-qty/M[s][0],p,charge,cash])
            pos.clear()

        if t%(DAY//6)==0:
            close_all(0,'rotate')
            locked |= cash<=base*.97
            halted |= cash<=peak*.88
            if not (locked or halted):
                equity=cash
                for s,w in signal(B,i).items():
                    ct,lot,mn,tick,mx=M[s]
                    p=fill(B[s][i][0],w,tick,slip)
                    budget=min(abs(w)*equity,.001*min(r[4] for r in B[s][i-13:i-1]))
                    size=math.floor(min(mx,budget/p/ct)/lot)*lot
                    if size<mn:
                        continue
                    qty=math.copysign(size*ct,w)
                    charge=abs(qty)*p*fee
                    cash-=charge
                    fees+=charge
                    pos[s]=(qty,p)
                    ledger.append([t,'open',s,qty/ct,p,charge,cash])
        worst=mark=cash
        gross=0
        for s,(qty,p) in pos.items():
            o,h,l,c,_=B[s][i]
            worst+=qty*((l if qty>0 else h)-p)
            mark+=qty*(c-p)
            gross+=abs(qty)*h
        stress=max(stress,1-worst/peak)
        if pos and (worst<=max(.97*base,.88*peak,.011*gross) or gross>1.15*worst):
            close_all(-1,'risk')
            locked=True
            halted |= cash<=peak*.88 or worst<=.011*gross
            mark=cash
        if (t+STEP)%DAY==0:
            close_all(3,'daily')
            mark=cash
            daily.append([day(t),cash,cash/base-1,int(cash>=base*1.05),locked,halted])
        check(math.isfinite(mark) and mark>0,'equity')
        peak=max(peak,mark)
        dd=max(dd,1-mark/peak)
    if paper:
        for row in ledger:
            print(*row)
    return dict(net=cash-10000,ret=cash/10000-1,fees=fees,funding_cost=funding,
                mdd=dd,stress_dd=stress,hits=sum(x[3] for x in daily),days=len(daily),
                fills=len(ledger),halted=halted),daily,ledger

def index(d):
    return (int(datetime(2026,12,d,tzinfo=timezone.utc).timestamp()*1000)-START)//STEP

def main():
    mode=sys.argv[1]
    if mode=='audit':
        return audit()
    check(mode in ('paper','backtest','test'),mode)
    inputs=load()
    if mode=='paper':
        return print(run(inputs,index(12),index(31),paper=True)[0])
    if mode=='test':
        import unittest
        class Tests(unittest.TestCase):
            def test_slippage(self):
                for direction in (-1,1):
                    self.assertEqual(fill(100,10000*direction,.01,.0003),fill(100,direction,.01,.0003))
            def test_future(self):
                i=index(12)
                self.assertEqual(signal(inputs[0],i),signal({s:a[:i-1] for s,a in inputs[0].items()},i))
            def test_risk(self):
                B,M,F=inputs
                i=index(12)
                copy={s:a[:] for s,a in B.items()}
                for a in copy.values():
                    for j in range(i-13,i-1):
                        a[j]=(*a[j][:4],1e8)
                    o,h,l,c,q=a[i]
                    a[i]=(o,o*1.20,o*.80,o,q)
                r,d,l=run((copy,M,F),i,i+288)
                self.assertTrue(r['halted'] and d[0][4])
                self.assertEqual(len(l),8)
            def test_replay(self):
                a=run(inputs,index(12),index(14))
                self.assertEqual(a,run(inputs,index(12),index(14)))
                self.assertAlmostEqual(a[0]['net'],-sum(x[3]*inputs[1][x[2]][0]*x[4]+x[5] for x in a[2])-a[0]['funding_cost'])
                self.assertTrue(a[0]['fills']>0)
            def test_gap(self):
                import io
                from unittest.mock import Mock
                p=Mock()
                p.open.return_value=io.StringIO(
                    'ts,open,high,low,close,contracts,base_volume,quote_volume_usdt,confirm\n'
                    f'{START+STEP},1,1,1,1,1,1,1,1\n')
                self.assertRaisesRegex(ValueError,'HALT .*0\\)',bars,p)
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
        sys.exit(int(not unittest.TextTestRunner().run(suite).wasSuccessful()))
    for name,a,b,sl in [('dev',3,12,.0003),('holdout',12,31,.0003),('stress',12,31,.001),('combined',3,31,.0003)]:
        r,d,l=run(inputs,index(a),index(b),sl)
        print(name,json.dumps(r))
        for suffix,header,rows in [('days','utc equity return hit locked halted',d),
                                   ('fills','bar_ms action symbol contracts price fee cash',l)]:
            with (ROOT/(name+'_'+suffix+'.csv')).open('w',newline='') as f:
                csv.writer(f).writerows([header.split()]+rows)

if __name__=='__main__':
    main()
