import sys,pathlib,tempfile,unittest,json,copy
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from replay import *

class ReplayChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=prices()
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=pathlib.Path(d.name)
        self.enterContext(offline())
    def test_cut(self):
        for i in (0,8,751,1463):
            t=START+i*H
            clipped={s:tuple({k:x for k,x in series.items() if k<=t} for series in self.data[s]) for s in S}
            self.assertEqual(frame(clipped,t),frame(self.data,t))
        first=frame(self.data,START)
        altered=copy.deepcopy(first)
        for b in altered['bars'].values():
            b[1]*=1.001
            b[7]=b[8]=b[1]
        a=Replay('full8')
        b=Replay('full8')
        a.advance(self.root,first)
        b.advance(self.root/'changed',altered)
        self.assertEqual([(x['symbol'],x['side']) for x in a.records],
                         [(x['symbol'],x['side']) for x in b.records])
    def test_strict(self):
        v=Replay('strict')
        self.assertRaisesRegex(Denied,'schedule',v.advance,self.root,frame(self.data,START))
        self.assertEqual(v.posts,0)
        self.assertTrue((self.root/'STOP').exists())
    def test_gaps(self):
        for j in [0,1]:
            data=dict(self.data)
            a=list(data['SOL'])
            a[j]=a[j].copy()
            del a[j][START]
            data['SOL']=a
            self.assertRaisesRegex(Denied,'missing',frame,data,START)
    def test_stale(self):
        v=Replay('full8')
        v.patch['BTC']={'ts':str(START)}
        self.assertRaisesRegex(Denied,'stale',v.advance,self.root,frame(self.data,START))
        self.assertEqual(v.posts,0)
    def test_changed(self):
        v=Replay('full8')
        v.advance(self.root,frame(self.data,START))
        v.intervals['SOL']=4*H
        self.assertRaisesRegex(Denied,'interval',v.advance,self.root,frame(self.data,START+H))
        self.assertEqual(len(v.positions),4)
        v.intervals['SOL']=8*H
        self.assertRaises(Denied,v.advance,self.root,frame(self.data,START+H))
    def test_restart(self):
        v=Replay('full8')
        f=frame(self.data,START)
        v.advance(self.root,f)
        # Fresh controller/SQLite handle each cycle; exchange persists.
        self.assertEqual(v.advance(self.root,f),'duplicate')
        self.assertEqual(v.posts,4)
        for h in range(1,7):
            v.advance(self.root,frame(self.data,START+h*H))
        self.assertEqual(v.posts,8)
        self.assertFalse(v.positions)
        self.assertAlmostEqual(float(v.cash-D(10000)),sum(float(x['pnl']-x['fee']) for x in v.records))
        self.assertTrue(all(x['fee']==x['executed']*x['price']*D(v.spec[INST[x['symbol']]]['ctVal'])*D('.0005') for x in v.records))
    def test_exit4(self):
        r,v,_,_=simulate(self.data,'full4',START,START+DAY)
        self.assertEqual(v.records[4]['utc'],iso(START+3*H+90000))
        self.assertFalse(r['residual'])
    def test_exit_partial(self):
        v=Replay('exit_half')
        for h in range(6):
            v.advance(self.root,frame(self.data,START+h*H))
        f=frame(self.data,START+6*H)
        self.assertRaisesRegex(Denied,'unsettled',v.advance,self.root,f)
        self.assertEqual(len(v.positions),4)
        last=v.records[-1]
        self.assertTrue(0<last['executed']<last['requested'])
        self.assertEqual(abs(v.positions[last['symbol']][0]),last['requested']-last['executed'])
        self.assertRaises(Denied,v.advance,self.root,f)
        self.assertEqual(v.posts,5)
    def test_ioc(self):
        for mode,num in [('entry_zero',0),('exit_zero',4),('impact6',0),('entry_half',1)]:
            r,v,_,_=simulate(self.data,mode,START,START+DAY)
            self.assertEqual(r['residual'],num)
            self.assertEqual(r['uncertain'],1)
            self.assertTrue(r['stop'])
            for x in v.records:
                if x['executed']==0:
                    self.assertEqual(x['fee'],0)
    def test_risk(self):
        v=Replay('full8')
        v.advance(self.root,frame(self.data,START))
        f=frame(self.data,START+H)
        for s,(n,p) in v.positions.items():
            row=f['bars'][s]
            row[4]=float(p)*(.7 if n>0 else 1.3)
            row[2]=min(row[2],row[4])
            row[3]=max(row[3],row[4])
        self.assertRaisesRegex(Denied,'loss/exposure',v.advance,self.root,f)
        self.assertTrue((self.root/'STOP').exists())
        self.assertEqual(v.posts,4)
        self.assertEqual(len(v.positions),4)
    def test_no_funding_imputation(self):
        r,v,_,_=simulate(self.data,'entry_half',START,START+DAY)
        rows=diagnostic(self.data,v,START,{s:{} for s in S})
        self.assertIsNone(rows[0]['cost24'])
        self.assertIsNone(rows[0]['delta24'])
    def test_prefix_orders(self):
        end=START+7*H
        prefix={s:tuple({k:x for k,x in series.items() if k<end} for series in self.data[s]) for s in S}
        _,cut,curve,_=simulate(prefix,'full8',START,end)
        _,full,all_rows,_=simulate(self.data,'full8',START,START+DAY)
        self.assertEqual(cut.records,full.records)
        self.assertEqual(curve,all_rows[:7])
    def test_saved_outputs(self):
        def load(file):
            with (ROOT/file).open() as f:
                return list(csv.DictReader(f))
        logs=load('orders.csv')
        path=load('equity.csv')
        for r in load('summary.csv'):
            selected=lambda x:(r['scenario'],r['group'])==(x['scenario'],x['group'])
            trade=list(filter(selected,logs))
            bars=list(filter(selected,path))
            self.assertEqual(len(trade),int(r['posts']))
            self.assertEqual(len(set(x['cid'] for x in trade)),len(trade))
            self.assertEqual(len(bars),int(r['bars']))
            self.assertAlmostEqual(float(r['net']),sum(float(x['pnl'])-float(x['fee']) for x in trade)+float(r['unrealized']))
            self.assertAlmostEqual(float(r['mdd']),max(float(x['dd']) for x in bars))
            self.assertAlmostEqual(float(r['gross']),float(bars[-1]['gross']))
            if r['scenario']=='strict':
                self.assertFalse(trade)
                self.assertTrue(r['stop'])
if __name__=='__main__':
    unittest.main()
