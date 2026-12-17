"""Paired synthetic measurements. Positive difference means less waiting."""
import csv
from statistics import mean
with open('demo.csv',encoding='utf-8-sig') as src:
    rows=list(csv.DictReader(src))
if not rows or len({r['seed'] for r in rows})!=len(rows):
    raise ValueError('Expected one pair per seed')
delta=[float(r['baseline'])-float(r['candidate']) for r in rows]
with open('out/delta.csv','w',newline='') as f:
    w=csv.writer(f)
    w.writerow(['seed','seconds_saved'])
    w.writerows((r['seed'],d) for r,d in zip(rows,delta))
with open('out/score.csv','w',newline='') as f:
    csv.writer(f).writerows([['score'],[mean(delta)]])
print('Synthetic pairs:',len(rows),'mean seconds saved:',mean(delta))
