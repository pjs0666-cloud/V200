import sys,pathlib,sqlite3,tempfile,json,unittest
from unittest.mock import patch
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from fixture import Exchange,H,T,INST,S,c,D
from controller import Denied,RateLimited

class Trial(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name)
        self.v=Exchange()
        self.block=patch('http.client.HTTPSConnection',side_effect=AssertionError('no network'))
        self.dial=self.block.start()
        self.addCleanup(self.block.stop)
    def tearDown(self):
        self.dial.assert_not_called()
    def reject(self,kind=Denied):
        before=self.v.posts
        self.assertRaises(kind,self.v.run,self.root)
        self.assertEqual(before,self.v.posts)
        self.assertTrue((self.root/'STOP').exists())
    def ledger(self):
        db=sqlite3.connect(self.root/'account.sqlite')
        try:
            return json.loads(db.execute('select state from account').fetchone()[0])
        finally:
            db.close()
    def test_off(self):
        self.assertRaises(Denied,c.run_reviewed_cycle,self.root,self.v.frame())
        self.assertFalse(list(self.root.iterdir()))
    def test_opening_mismatch(self):
        self.v.cash=D('9999.99999999')
        self.reject()
        self.v.cash=D('10000')
        self.reject()
    def test_opening_higher(self):
        self.v.cash=D('15000')
        self.reject()
    def test_exact_separate_opening(self):
        self.v.expected='3478.12'
        self.v.cash=D(self.v.expected)
        self.assertEqual(self.v.run(self.root)['positions'],4)
        self.assertEqual(self.ledger()['base'],'3478.12')
    def test_open_position(self):
        self.v.positions['ETH']=(D('1'),D('2500.0'))
        self.reject()
    def test_position_drift(self):
        self.v.run(self.root)
        self.v.positions.pop(next(iter(self.v.positions)))
        self.reject()
    def test_balance_drift(self):
        self.v.run(self.root)
        self.v.cash+=1
        self.reject()
    def test_duplicate(self):
        self.v.run(self.root)
        self.assertEqual(self.v.run(self.root),'duplicate')
        self.assertEqual(self.v.posts,4)
    def test_preflight_blocks(self):
        for mode,reason in [('mode','account mismatch'),('leverage','unsupported leverage'),
                            ('bill','funding ledger unsupported'),('pending','pending orders'),
                            ('missing','missing or duplicate schedule')]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                v=Exchange()
                v.mode=mode
                self.assertRaisesRegex(Denied,reason,v.run,folder)
                self.assertEqual(v.posts,0)
                self.assertTrue((pathlib.Path(folder)/'STOP').exists())
                v.mode='ok'
                self.assertRaisesRegex(Denied,'manual stop',v.run,folder)
                self.assertEqual(v.posts,0)
    def test_forecast_never_posted(self):
        with tempfile.TemporaryDirectory() as folder:
            v=Exchange()
            v.rates={s:'-0.099' for s in S}
            self.assertEqual(self.v.run(self.root),v.run(folder))
    def test_status(self):
        for state in ['processing','',None,'other']:
            with tempfile.TemporaryDirectory() as folder:
                v=Exchange()
                v.patch['BTC']={'settState':state}
                self.assertRaises(Denied,v.run,folder)
                self.assertEqual(v.posts,0)
                v.patch={}
                self.assertRaises(Denied,v.run,folder)
    def test_stale(self):
        self.v.patch['XRP']={'ts':str(self.v.now-30001)}
        self.reject()
    def test_shift(self):
        self.v.run(self.root)
        self.v.now+=H
        self.v.offset['ETH']=H
        self.reject()
        self.assertEqual(len(self.ledger()['pos']),4)
    def test_interval_change(self):
        self.v.run(self.root)
        self.v.now+=H
        self.v.intervals['BTC']=4*H
        self.reject()
    def test_rollovers(self):
        v=self.v
        for hour in (0,8,16,24):
            with self.subTest(hour=hour):
                v.now=T+hour*H-1000
                prior=c.schedule(v.now,{s:v.calendar(s) for s in S},{},{})
                v.now+=1000
                after={s:v.calendar(s) for s in S}
                self.assertEqual(c.schedule(v.now,after,prior,{})['BTC'][0],v.now+8*H)
                self.assertRaises(Denied,c.schedule,v.now,after,prior,{'BTC':[1,1]})
                delayed=dict(after)
                delayed['ETH']=dict(after['ETH'],ts=str(v.now-1))
                self.assertRaises(Denied,c.schedule,v.now,delayed,prior,{})
                for k in ['fundingTime','nextFundingTime','ts','settState']:
                    rows={s:dict(r) for s,r in after.items()}
                    del rows['SOL'][k]
                    self.assertRaises((KeyError,Denied),c.schedule,v.now,rows,prior,{})
    def test_all_day(self):
        for i in range(24):
            result=self.v.run(self.root)
            self.assertEqual(result['positions'],4 if i<6 else 0)
            self.v.now+=H
        self.assertEqual(self.v.posts,8)
        self.assertEqual(D(self.ledger()['cash']),self.v.cash)
    def test_nonstandard_window(self):
        self.v.intervals['ETH']=4*H
        self.v.offset['ETH']=H//2
        for i in range(4):
            result=self.v.run(self.root)
            self.assertEqual(result['positions'],4 if i<3 else 0)
            self.v.now+=H
    def test_no_entry_near_settlement(self):
        self.v.intervals['SOL']=2*H
        self.assertEqual(self.v.run(self.root)['orders'],0)
        self.assertEqual(self.v.posts,0)
    def test_delayed_settlement(self):
        self.v.patch['ETH']={'fundingTime':str(self.v.now-1)}
        self.reject()
    def test_stale_frame(self):
        self.assertRaises(Denied,self.v.run,self.root,dict(self.v.frame(),asof=self.v.now-31000))
        self.assertEqual(self.v.posts,0)
    def test_timeout_no_fill(self):
        self.v.mode='before'
        self.assertRaises(TimeoutError,self.v.run,self.root)
        self.v.mode='ok'
        self.reject(Denied)
        self.assertEqual(self.v.posts,1)
    def test_timeout_after_fill(self):
        self.v.mode='after'
        self.assertRaises(TimeoutError,self.v.run,self.root)
        self.v.mode='ok'
        self.reject()
        self.assertEqual(len(self.ledger()['pos']),1)
        self.reject()
        self.assertEqual(self.v.posts,1)
    def test_exit_not_assumed(self):
        for _ in range(6):
            self.v.run(self.root)
            self.v.now+=H
        self.v.mode='exit_unknown'
        self.assertRaises(TimeoutError,self.v.run,self.root)
        self.assertEqual(len(self.ledger()['pos']),4)
        self.v.mode='ok'
        self.reject(Denied)
        self.assertEqual(len(self.v.positions),4)
    def test_partial(self):
        self.v.mode='partial'
        self.assertRaises(Denied,self.v.run,self.root)
        self.assertEqual(len(self.v.positions),1)
        self.reject()
    def test_429(self):
        for mode in ('429','post429'):
            with tempfile.TemporaryDirectory() as folder:
                v=Exchange()
                v.mode=mode
                self.assertRaises(RateLimited,v.run,folder)
                calls=v.calls
                self.assertRaises(Denied,v.run,folder)
                self.assertEqual(calls,v.calls)
    def test_manual(self):
        (self.root/'STOP').touch()
        self.reject()
        self.assertEqual(self.v.calls,0)
    def test_corrupt_ledger(self):
        self.v.run(self.root)
        state=self.ledger()
        state['cash']=str(D(state['cash'])+D('0.00000001'))
        db=sqlite3.connect(self.root/'account.sqlite')
        with db:
            db.execute('UPDATE account SET state=?',(json.dumps(state),))
        db.close()
        self.assertRaisesRegex(Denied,'balance mismatch',self.v.run,self.root)
        self.assertEqual(self.v.posts,4)
    def test_bad_price_collar(self):
        b=self.v.frame()
        b['bars']['BTC'][8]*=1.02
        self.assertRaisesRegex(Denied,'bad quote',self.v.run,self.root,b)
        self.assertEqual(self.v.posts,0)
    def test_missing_bar(self):
        self.v.run(self.root)
        self.v.now+=2*H
        self.assertRaisesRegex(Denied,'bar gap',self.v.run,self.root)
        self.assertEqual(self.v.posts,4)
    def test_existing_fill_changed(self):
        self.v.run(self.root)
        next(iter(self.v.orders.values()))['fee']='0'
        self.assertRaisesRegex(Denied,'fill drift',self.v.run,self.root)
        self.assertEqual(self.v.posts,4)
    def test_new_interval_while_flat(self):
        self.v.intervals['ETH']=2*H
        self.v.run(self.root)
        self.v.now+=H
        self.v.intervals['ETH']=4*H
        self.assertRaisesRegex(Denied,'interval changed',self.v.run,self.root)
        self.assertEqual(self.v.posts,0)
if __name__=='__main__':
    unittest.main()
