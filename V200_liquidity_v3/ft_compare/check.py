import json,logging
from pathlib import Path
import pandas as pd,numpy as np
from freqtrade.configuration import Configuration
from freqtrade.enums import RunMode
from freqtrade.exchange import Okx
import freqtrade.optimize.backtesting as bt
root=Path(__file__).resolve().parent
raw=(Path.home()/'Downloads/OKX_AI_Trading_Dashboard_V4.html').read_text(encoding='utf8')
prices=json.JSONDecoder().raw_decode(raw.split('const PRICES=',1)[1])[0]
bt.update_liquidation_prices=lambda *a,**kw:None
def run(k,stack):
 q=pd.read_csv(root/f'q{k}.csv',parse_dates=['time','exit'])
 data={}
 for s in q.symbol.unique():
    d=pd.DataFrame(prices[s]['4h'],columns=['date','open','high','low','close','volume','unused']).drop(columns='unused')
    d.date=pd.to_datetime(d.date,utc=True)
    data[s+'/USDT:USDT']=d[d.date>='2026-06-29'].sort_values('date').drop_duplicates('date').reset_index(drop=True)
 c=dict(exchange=dict(name='okx',pair_whitelist=list(data),pair_blacklist=[]),stake_currency='USDT',stake_amount=1000,dry_run_wallet=10000,tradable_balance_ratio=1,max_open_trades=4,dry_run=True,timeframe='4h',trading_mode='futures',margin_mode='isolated',pairlists=[dict(method='StaticPairList')],entry_pricing=dict(price_side='same'),exit_pricing=dict(price_side='same'),fee=0.0,v200_k=k)
 path=root/f'config{k}.json'
 path.write_text(json.dumps(c,indent=2))
 config=Configuration(dict(config=[str(path)],user_data_dir=str(root),strategy='V200'),RunMode.BACKTEST).get_config()
 logging.disable(logging.WARNING)
 config["position_stacking"]=stack
 ex=Okx(config,validate=False)
 ex._markets={p:dict(symbol=p,base=p.split('/')[0],quote='USDT',settle='USDT',type='swap',swap=True,contract=True,linear=True,active=True,contractSize=1,precision=dict(price=1e-12,amount=1e-10),limits={}) for p in data}
 ex.market_is_tradable=lambda *a:True
 ex.get_max_leverage=lambda *a:1
 ex.get_min_pair_stake_amount=lambda *a,**kw:0
 ex.get_max_pair_stake_amount=lambda *a,**kw:1e10
 b=bt.Backtesting(config,exchange=ex)
 b._run_funding_fees=lambda *a,**kw:None
 st=b.strategylist[0]
 b._set_strategy(st)
 result=b.backtest(st.advise_all_indicators(data),pd.Timestamp('2026-06-29',tz='UTC'),pd.Timestamp('2026-12-23 20:00',tz='UTC'))['results']
 print(k,len(result))
 result.to_csv(root/f'fills{k}_{stack}.csv',index=False)
 ex.close()
for k in (20,15):
 for stack in (False,True):run(k,stack)
