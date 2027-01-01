from freqtrade.strategy import IStrategy
import pandas as pd
from pathlib import Path
class V200(IStrategy):
    timeframe='4h'
    can_short=True
    stoploss=-1.0
    minimal_roi={}
    def bot_start(self,**kwargs):
        if self.config['runmode'].value!='backtest': raise ValueError('Offline only')
        self.q=pd.read_csv(Path(__file__).resolve().parents[1]/('q%s.csv'%self.config['v200_k']),usecols=['symbol','time','ensemble'])
        self.q.time=pd.to_datetime(self.q.time,utc=True)
    def populate_indicators(self,dataframe,metadata):
        q=self.q[self.q.symbol==metadata['pair'].split('/')[0]]
        dataframe['prediction']=dataframe.date.map(q.set_index('time').ensemble)
        return dataframe
    def populate_entry_trend(self,dataframe,metadata):
        dataframe['enter_long']=(dataframe.prediction>0).astype(int)
        dataframe['enter_short']=(dataframe.prediction<0).astype(int)
        return dataframe
    def populate_exit_trend(self,dataframe,metadata):
        dataframe['exit_long']=dataframe['exit_short']=0
        return dataframe
    def custom_exit(self,pair,trade,current_time,**kwargs):
        if current_time>trade.open_date_utc:return 'one_bar'
