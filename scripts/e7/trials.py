import quiet
from irqcost import zero
from paper_v2 import collect as c, checks
from pathlib import Path
import sys,json,os,random,itertools,time
R=Path(__file__).resolve().parent
name=sys.argv[1]
main=name in ('quiet1','quiet2')
pins={name:[35,36,37],'sizes':[41,42,43],'xtest':[44,45,46],'storage':[47,48,49]}[name]
os.sched_setaffinity(0,{pins[2]})
D=R/(name if main else 'E9-'+name)
D.mkdir(exist_ok=True)
groups='BS'
models={k:c.profile(R/('main' if main else 'sizes'),k) for k in groups}
for key in ['linux','tee','overlay']:assert len({m['images'][key]['sha256'] for m in models.values()})==1
order=list(itertools.permutations(groups))*(6 if main else 5)
random.Random(728+int(name[-1]) if main else 728).shuffle(order)
c.put(D/'plan.json',dict(models=models,pins=pins,order=order,alg=zero.design(),hashes={str(f.relative_to(c.ROOT)):c.sha(f) for f in [Path(__file__).resolve(),c.ROOT/'scripts/e9/collect.py',c.ROOT/'scripts/paper_v2/collect.py']}))
for i,arms in enumerate(order):
 for group in arms:
  path=D/f'{i:02}-{group}'
  if main:
   path.mkdir()
   g=zero.Trace(models[group],path)
   r=dict(start=time.time(),trials=[])
   try:
    g.boot()
    r['affinity']=g.pins(*pins[:2])
    for a in sorted(zero.COMMANDS,key=lambda x:x!=zero.design()[i][1]):
     for n in (20,200,200,200,200):
      t=g.trial(a,n,0)
      r['trials'].append(t)
      assert not t['rc'] and not t['after']['events']
    r['last']=g.pins(*pins[:2],apply=False)
   finally:
    g.close()
    r['end']=time.time()
    c.put(path/'raw.json',r)
  else:
   args=(c.sizes,i,group) if name=='sizes' else (c.business,i,group,name=='storage')
   c.capture(R/'sizes',path,group,*args)
   checks.boot(path,json.loads((path/'raw.json').read_text()))
  print(path.name,'PASS',flush=True)
