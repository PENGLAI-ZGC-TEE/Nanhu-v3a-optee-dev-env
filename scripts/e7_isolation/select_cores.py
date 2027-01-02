"""Choose distinct, lightly loaded physical cores before observing any benchmark."""
import csv,json,os,sys,time
from pathlib import Path
from statistics import mean
from newbench.wave_host import read,busy
d=Path(sys.argv[1])
cpus=Path('/sys/devices/system/cpu')
allowed=os.sched_getaffinity(0)
groups={}
for i in sorted(allowed):
    root=cpus/f'cpu{i}'
    siblings=tuple(map(int,(root/'topology/thread_siblings_list').read_text().split(',')))
    if len(siblings)==2 and set(siblings)<=allowed and 0 not in siblings:
        groups[siblings]=next(root.glob('node[0-9]*')).name
a=read()
samples={k:[] for k in groups}
with (d/'preflight.csv').open('x') as f:
    w=csv.writer(f)
    w.writerow(['time','cpu','sibling','cpu_pct','sibling_pct'])
    for _ in range(30):
        time.sleep(1)
        b=read()
        for k in groups:
            v=[busy(a,b,i) for i in k]
            samples[k].append(v)
            w.writerow([time.time(),*k,*v])
        a=b
def rank(k):
    x=[sum(t) for t in samples[k]]
    return mean(x)+sorted(x)[-3]+max(x)*.2
plans=[]
for node in sorted(set(groups.values())):
    keys=sorted([k for k,n in groups.items() if n==node],key=rank)
    if len(keys)>=18:
        plans.append((sum(rank(k) for k in keys[:18]),node,keys))
_,node,keys=min(plans)
def choose(k):
    return k[max(range(2),key=lambda j:mean(v[j] for v in samples[k]))]
pins=[[choose(keys[i+j]) for j in (6,0,12)] for i in range(6)]
monitor=choose(min((k for k in groups if k not in keys[:18]),key=rank))
plan=dict(node=node,pins=pins,monitor=monitor,sibling={i:next(j for j in k if j!=i) for k in groups for i in k},scores={k[0]:round(rank(k),3) for k in groups})
(d/'cores.json').write_text(json.dumps(plan,indent=2))
print(node,pins,monitor)
