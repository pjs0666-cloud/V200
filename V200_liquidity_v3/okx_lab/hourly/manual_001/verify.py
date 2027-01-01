from pathlib import Path
import csv,json,math,hashlib
p=Path(__file__).resolve().parent
def read(name):
    with (p/name).open() as f:return list(csv.DictReader(f))
r=json.loads((p/'report.json').read_text())
a=read('files.csv'); b=read('pairs.csv')
assert len(a)==len(set(x['file'] for x in a))==290
assert len(set(x['symbol'] for x in a))==58
assert all(hashlib.sha256((Path(r['root'])/x['file']).read_bytes()).hexdigest()==x['sha256'] for x in a)
assert len(b)==r['stats']['all']['count']==87
assert abs(math.fsum(float(x['net']) for x in b)-r['net'])<1e-7
assert all(float(x['max_close_gap'])==0 for x in b)
assert r['approved']==False
print('PASS manual offline / 290 source hashes / 58 symbols / 87 pairs / ledger and closing prices')
