"""Offline only. The strategy never receives a realized funding-event table."""
import pathlib,sys,csv,json,tempfile,copy,math,sqlite3
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal as D
from unittest.mock import patch
import pyarrow.feather as ft
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT.parent/'review_candidate'))
from fixture import Exchange,Response,H,S,INST,c
from transport import Denied
from contextlib import contextmanager
DATA=pathlib.Path.home()/'OKX_V160/user_data/data/okx/futures'
DAY=24*H
START=1790812800000
END=1796083200000
MODES=('strict','full8','full4','entry_half','entry_zero','exit_half','exit_zero','impact6')
def iso(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()
def save(file,rows):
    if not rows:
        return
    with (ROOT/file).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def read(s,k):
    table=ft.read_table(DATA/(s+'_USDT_USDT-1h-'+k+'.feather'))
    times=table[0].cast('int64').to_pylist()
    c.guard(str(table[0].type)=='timestamp[ms, tz=UTC]' and times==sorted(set(times)),'time schema')
    return table,times
def prices():
    out={}
    for s in S:
        x,tx=read(s,'futures')
        m,tm=read(s,'mark')
        closes=dict(zip(tx,x['close'].to_pylist()))
        marks=dict(zip(tm,zip(*(m[k].to_pylist() for k in ('low','high','close','open')))))
        out[s]=(closes,marks)
    return out

def frame(data,t):
    bars={}
    for s in S:
        x,m=data[s]
        try:
            hist=[x[t-j*H] for j in range(25,0,-1)]
            px=x[t]
            lo,hi,mark,o=m[t]
        except KeyError:
            raise Denied('missing price or mark') from None
        c.guard(all(isinstance(v,(float,int)) and math.isfinite(v) and v>0 for v in [*hist,px,lo,hi,mark,o])
                and lo<=min(o,mark)<=max(o,mark)<=hi,'price quality')
        # A synthetic flat book at the just-closed price. Never read the following bar.
        bars[s]=[hist,px,lo,hi,mark,o,0,px,px]
    return dict(t=t,confirmed=True,asof=t+H+90000,bars=bars)

class Replay(Exchange):
    def __init__(self,scenario):
        super().__init__()
        self.scenario=scenario
        self.records=[]
        self.intervals=dict.fromkeys(S,(4 if scenario=='full4' else 8)*H)
        self.book={}
        self.fees=D(0)
        self.rounds=0
        if scenario=='strict':
            self.mode='missing'
    def calendar(self,s):
        c.guard(self.scenario!='strict','no contemporaneous schedule')
        return super().calendar(s)
    def respond(self,method,path,body):
        if self.scenario=='strict' and path.startswith('/api/v5/public/funding-rate?'):
            return Response([],200)
        if method!='POST':
            response=super().respond(method,path,body)
            if path.startswith('/api/v5/account/positions?'):
                rows=json.loads(response.buf)['data']
                for row in rows:
                    row['upl']=format(D(row['upl']),'f')
                return Response(rows,200)
            return response
        p=json.loads(body)
        cid=p['clOrdId']
        c.guard(path=='/api/v5/trade/order' and cid not in self.orders and p['ordType']=='ioc','IOC only')
        self.posts+=1
        s=p['instId'].split('-')[0]
        ct=D(self.spec[INST[s]]['ctVal'])
        lot=D(self.spec[INST[s]]['lotSz'])
        n=D(p['sz'])
        phase='exit' if p['reduceOnly'] else 'entry'
        sign=1 if p['side']=='buy' else -1
        px=D(p['px'])
        filled=n
        reason='assumed_limit_fill'
        if self.scenario==phase+'_half':
            filled=(n/lot//2)*lot
            reason='half_rounded_down'
        if self.scenario==phase+'_zero':
            filled=D(0)
            reason='no_liquidity'
        if self.scenario=='impact6':
            required=D(str(self.book[s]))*(1+D('0.0006')*sign)
            if sign*(required-px)>0:
                filled=D(0)
                reason='outside_limit'
        qty=sign*filled
        pnl=D(0)
        if filled and p['reduceOnly']:
            prior,avg=self.positions[s]
            c.guard(prior*qty<0 and abs(prior)>=filled,'bad exit')
            pnl=-qty*ct*(px-avg)
            if prior+qty:
                self.positions[s]=(prior+qty,avg)
            else:
                del self.positions[s]
                self.rounds+=1
        elif filled:
            c.guard(s not in self.positions,'duplicate')
            self.positions[s]=(qty,px)
        fee=abs(qty)*ct*px*D('.0005')
        self.fees+=fee
        self.cash+=pnl-fee
        oid=str(self.posts)
        state='filled' if filled==n else 'canceled'
        self.orders[cid]=dict(p,ordId=oid,state=state,accFillSz=str(filled),avgPx=str(px if filled else 0),
                              fee=format(-fee,'f'),feeCcy='USDT',pnl=format(pnl,'f'))
        self.records.append(dict(utc=iso(self.now),symbol=s,phase=phase,side=p['side'],cid=cid,requested=n,
            executed=filled,limit=px,price=px if filled else '',fee=fee,pnl=pnl,reason=reason,state=state))
        return Response([dict(sCode='0',ordId=oid,clOrdId=cid)],200)

    def value(self):
        unreal=gross=D(0)
        for s,(q,p) in self.positions.items():
            ct=D(self.spec[INST[s]]['ctVal'])
            m=D(str(self.marks[s]))
            unreal+=q*ct*(m-p)
            gross+=abs(q)*ct*m
        return self.cash+unreal,gross

    def advance(self,folder,f):
        self.now=f['asof']
        self.marks={s:b[4] for s,b in f['bars'].items()}
        self.book={s:b[1] for s,b in f['bars'].items()}
        return self.run(folder,f)

@contextmanager
def offline():
    # Reuse an unmodified verified context. Only the in-memory fixture accepts calls.
    ctx=c.tls.verified_context()
    with patch.object(c.tls,'verified_context',return_value=ctx),patch('http.client.HTTPSConnection',side_effect=AssertionError('network forbidden')) as dial:
        yield
        dial.assert_not_called()

def simulate(data,mode,start,end):
    v=Replay(mode)
    peak=base=D(10000)
    dd=D(0)
    hits=days=0
    reason=''
    daily=[]
    path=[]
    with tempfile.TemporaryDirectory() as folder:
        for t in range(start,end,H):
            try:
                f=frame(data,t)
                v.advance(folder,f)
            except Denied as err:
                reason=str(err)
                if reason=='unsettled order' and v.records:
                    reason+=' '+v.records[-1]['reason']
            equity,gross=v.value()
            peak=max(peak,equity)
            dd=max(dd,1-equity/peak)
            path.append(dict(bar=iso(t),equity=equity,cash=v.cash,gross=gross,dd=dd,stop=reason))
            if (t+H)%DAY==0 or reason:
                complete=(t+H)%DAY==0 and not reason
                hit=int(equity>=base*D('1.05')) if complete else None
                days+=int(complete)
                hits+=hit or 0
                daily.append(dict(day=iso(t)[:10],complete=complete,end_equity=equity,ret=equity/base-1,hit=hit,stop=reason))
                base=equity
            if reason:
                break
        unresolved=0
        with sqlite3.connect(str(pathlib.Path(folder)/'account.sqlite')) as db:
            unresolved=db.execute("SELECT count(*) FROM intents WHERE status='uncertain'").fetchone()[0]
        db.close()
    result=dict(scenario=mode,start=iso(start),last_bar=iso(t),bars=len(path),days=days,
        net=float(equity-10000),ret=float(equity/10000-1),mdd=float(dd),posts=v.posts,
        fills=sum(x['executed']>0 for x in v.records),roundtrips=v.rounds,hits=hits,fees=float(v.fees),
        residual=len(v.positions),gross=float(gross),unrealized=float(equity-v.cash),
        uncertain=unresolved,stop=reason)
    return result,v,path,daily

def diagnostic(data,book,t,rates):
    # Independent post-stop marking. These rates never feed frame() or simulation.
    rows=[]
    for s,(n,p) in book.positions.items():
        ct=D(book.spec[INST[s]]['ctVal'])
        marks=data[s][1]
        end=t+DAY
        pnl=n*ct*(D(str(marks[end][2]))-D(str(marks[t][2])))
        cost=D(0)
        count=0
        for ts,v in rates[s].items():
            if t+H+90000<ts<=end+H:
                cost+=n*ct*D(str(marks[ts][3]))*D(str(v))
                count+=1
        rows.append(dict(symbol=s,contracts=n,entry=p,mark=marks[t][2],mark24=marks[end][2],
            pnl24=float(pnl),events=count,cost24=float(cost) if count==3 else None,
            delta24=float(pnl-cost) if count==3 else None))
    return rows

def main():
    data=prices()
    cases=[]
    samples=[]
    paths=[]
    daily=[]
    with offline():
        for t in range(START,END,DAY):
            r,v,_,_=simulate(data,'full8',t,t+DAY)
            samples.append(r)
        save('isolated_days.csv',samples)
        first=next((r for r in samples if r['roundtrips']==4 and not r['stop']),None)
        trial=int(datetime.fromisoformat(first['start']).timestamp()*1000) if first else None
        for group,start,end in [('continuous',START,END),('conditional',trial,trial+DAY if trial else None)]:
            if start is None:
                continue
            for mode in MODES:
                r,v,path,ds=simulate(data,mode,start,end)
                cases.append((group,r,v,start+(r['bars']-1)*H))
                paths.extend(dict(group=group,scenario=mode,**x) for x in path)
                daily.extend(dict(group=group,scenario=mode,**x) for x in ds)
                print(group,mode,r['bars'],round(r['net'],3),round(r['mdd']*100,3),r['posts'],r['fills'],r['roundtrips'],r['hits'],r['residual'],round(r['gross'],2),r['stop'])
    save('summary.csv',[dict(group=g,**r) for g,r,v,t in cases])
    save('orders.csv',[dict(group=g,scenario=r['scenario'],**x) for g,r,v,t in cases for x in v.records])
    save('equity.csv',paths)
    save('daily.csv',daily)
    # Only after all decision outputs have been written, inspect event data for residual diagnostics.
    rates={}
    for s in S:
        table,ts=read(s,'funding_rate')
        rates[s]=dict(zip(ts,table['funding_rate'].to_pylist()))
    save('residual.csv',[dict(group=g,scenario=r['scenario'],**x) for g,r,v,t in cases for x in diagnostic(data,v,t,rates)])
if __name__=='__main__':
    main()
