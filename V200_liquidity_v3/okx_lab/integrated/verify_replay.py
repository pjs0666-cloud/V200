import sys,pathlib,tempfile
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from app import App,offline,replay,check,ROOT
with tempfile.TemporaryDirectory() as temp:
    folder=pathlib.Path(temp)
    it=offline()
    t,b,m=next(it)
    a=App(folder,m)
    try:
        a.reconcile()
        a.apply(t,b,t+3600000,t+3600000)
        check(len(a.v.positions())==4,'open')
    finally:
        a.close()
    result=replay(folder)
    check(result==replay(folder),'restart')
    for name in ('fills.csv','venue_fills.csv','days.csv','report.json'):
        check((folder/name).read_bytes()==(ROOT/'replay'/name).read_bytes(),name)
    print('Reopened with 4 positions. Identical ledgers and report.',result)
