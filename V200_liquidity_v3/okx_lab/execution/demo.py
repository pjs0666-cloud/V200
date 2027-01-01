import sys,pathlib,tempfile,time
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from guard import Guard,MockHTTP

def main():
    with tempfile.TemporaryDirectory() as folder:
        http=MockHTTP()
        guard=Guard(folder,http)
        btc='BTC-USDT-SWAP'
        eth='ETH-USDT-SWAP'
        marks={btc:'50000',eth:'2000'}
        for key,s,side,reduce in [('demo1',btc,'buy',False),('demo2',eth,'sell',False),
                                  ('demo2',eth,'sell',False),('demo3',btc,'sell',True),
                                  ('demo4',eth,'buy',True)]:
            print(key,guard.cycle(marks,(key,s,side,'1',marks[s],reduce),asof=time.time()))
        print('reopen',Guard(folder,http).cycle(marks,asof=time.time()))
        guard.stop()
        print('stop',guard.cycle(marks,asof=time.time()),'mock posts',http.posts)
if __name__=='__main__':
    main()
