import math,statistics,json
from pathlib import Path
H=3600000
S='BTC ETH SOL XRP DOGE ADA'.split()
def require(ok,why):
    if not ok:
        raise ValueError(why)

def contracts(data):
    out={}
    for x in data:
        s=x['instId'].split('-')[0]
        if s in S and x['instId']==s+'-USDT-SWAP':
            require(x['state']=='live' and x['ctType']=='linear' and x['ctValCcy']==s,'contract')
            out[s]=tuple(float(x[k]) for k in ['ctVal','lotSz','minSz','tickSz','maxMktSz'])
            require(all(math.isfinite(z) and z>0 for z in out[s]),'spec')
    require(set(out)==set(S),'universe')
    return out

def initial():
    return dict(last=None,cash=10000.,peak=10000.,base=10000.,pos={},fees=0.,fund=0.,dd=0.,stop=False,fills=0,lev=0.)

slip=.0003
delay=0
def price(p,q,tick):
    return (math.ceil if q>0 else math.floor)(p*(1+math.copysign(slip,q))/tick)*tick

def step(a,t,bar,spec,gate=None):
    if a['last']==t:
        return []
    require(a['last'] is None or t==a['last']+H,'gap or reversal')
    require(not a['stop'],'halted')
    hr=t//H%24
    logs=[]
    if hr==0:
        require(not a['pos'],'overnight')
        a['base']=a['cash']
        a['lev']=0.
    worst=mark=a['cash']
    gross=0.
    for s in S:
        # 25 prior futures closes, execution quote, mark low/high/close/open, event rate
        hist,p,l,h,c,o,r=bar[s][:7]
        require(len(hist)==25 and all(math.isfinite(v) and v>0 for v in [*hist,p,l,h,c,o])
                and l<=min(o,c)<=max(o,c)<=h and math.isfinite(r) and abs(r)<.1,'bad bar')
        if s in a['pos']:
            q,e=a['pos'][s]
            cost=q*o*r
            a['cash']-=cost
            a['fund']+=cost
            worst+=q*((l if q>0 else h)-e)-cost
            mark+=q*(c-e)-cost
            gross+=abs(q)*h
    # Include estimated exit costs in the loss budget before the next decision.
    reserve=sum(abs(q)*(bar[s][3]*(.0005+slip)+spec[s][3]) for s,(q,e) in a['pos'].items())
    risk=worst-reserve<=max(.97*a['base'],.88*a['peak'],.011*gross) or gross>1.45*worst
    if hr==22 or risk:
        for s,(q,e) in a['pos'].items():
            _,p,l,h,*_=bar[s]
            px=price((min(l,p) if q>0 else max(h,p)) if risk else p,-q,spec[s][3])
            fee=abs(q)*px*.0005
            a['cash']+=q*(px-e)-fee
            a['fees']+=fee
            logs.append([s,-q,px,'risk' if risk else 'exit'])
        a['pos']={}
        mark=a['cash']
        a['stop']=worst-reserve<=max(.88*a['peak'],.011*gross) or mark<=.88*a['peak']
    elif hr==delay:
        v={}
        score={}
        for s in S:
            x=bar[s][0]
            v[s]=max(.001,statistics.pstdev(b/u-1 for u,b in zip(x,x[1:])))
            score[s]=(x[-1]/x[0]-1)/v[s]
        order=sorted(S,key=score.get)
        lev=min(1.25,.018/(statistics.median(v.values())*math.sqrt(24)))
        pairs=[(order[:2],-1),(order[-2:],1)]
        for pair,d in pairs if gate is None or gate(order) else []:
            for s in pair:
                ct,lot,mn,tick,mx=spec[s]
                w=min(.35,lev*.5/v[s]/sum(1/v[k] for k in pair))
                book=bar[s][7:]
                px=price(book[int(d>0)] if book else bar[s][1],d,tick)
                size=math.floor(min(mx,a['base']*w/px/ct)/lot)*lot
                require(size>=mn,'below lot')
                q=d*size*ct
                fee=abs(q)*px*.0005
                a['fees']+=fee
                a['cash']-=fee
                a['pos'][s]=[q,px]
                a['lev']+=abs(q)*px/a['base']
                logs.append([s,q,px,'entry'])
        mark=a['cash']+sum(q*(bar[s][1]-e) for s,(q,e) in a['pos'].items())
    require(math.isfinite(mark) and mark>0 and a['lev']<=1.250001,'equity/exposure')
    a['peak']=max(a['peak'],mark)
    a['dd']=max(a['dd'],1-mark/a['peak'])
    a.update(last=t,fills=a['fills']+len(logs),equity=mark)
    return logs
