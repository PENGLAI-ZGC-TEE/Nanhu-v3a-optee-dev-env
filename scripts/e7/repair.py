"""Repeat an entire matched unit only for a logged out-of-window observation."""
import os,sys,json,shutil
from pathlib import Path
from paper_v2.build import put
R=Path(__file__).resolve().parent
def read(f):return json.loads(f.read_text())
def invalid(p):
 return [(t['algorithm'],s) for t in read(p/'raw.json')['trials'] for s in t['slots'] if s[1]>=201]
for name in sys.argv[1:]:
 d=R/name
 plan=read(d/'plan.json')
 if name.startswith('quiet'):
  import quiet
  from irqcost import zero
  from paper_v2.collect import profile
  import time
  for i,arms in enumerate(plan['order']):
   paths=[d/f'{i:02}-{g}' for g in arms]
   bad={p.name:invalid(p) for p in paths if invalid(p)}
   if not bad:continue
   saved=R/(name+'_invalid_'+str(i))
   saved.mkdir()
   put(saved/'reason.json',bad)
   shutil.copy(d/'plan.json',saved)
   print(saved,bad,flush=True)
   pins=plan['pins']
   os.sched_setaffinity(0,{pins[2]})
   for p in paths:shutil.move(p,saved/p.name)
   for g,p in zip(arms,paths):
    p.mkdir()
    m=profile(R/'main',g)
    assert m==plan['models'][g]
    guest=zero.Trace(m,p)
    r=dict(start=time.time(),trials=[])
    try:
     guest.boot()
     r['affinity']=guest.pins(*pins[:2])
     for a in sorted(zero.COMMANDS,key=lambda x:x!=plan['alg'][i][1]):
      for n in (20,200,200,200,200):
       t=guest.trial(a,n,0)
       r['trials'].append(t)
       assert not t['rc'] and not t['after']['events']
     r['last']=guest.pins(*pins[:2],apply=False)
    finally:
     guest.close()
     r['end']=time.time()
     put(p/'raw.json',r)
    assert not invalid(p)
    print(name,p.name,'PASS',flush=True)
 else:
  import timeline
  from irqbench import balanced as b
  b.PINS=plan['cpus']
  b.configure()
  os.sched_setaffinity(0,{b.PINS[2]})
  audit=list(__import__('csv').DictReader(open(d/'report/audit.csv')))
  for row in audit:
   if row['result']=='PASS':continue
   assert row['reason']=='slot outside test'
   i=int(row['block'])
   p=d/f'{i:02}-hardened'
   assert invalid(p)
   saved=R/(name+'_invalid_'+str(i))
   saved.mkdir()
   put(saved/'reason.json',{p.name:invalid(p)})
   shutil.copy(d/'plan.json',saved)
   shutil.copytree(d/'report',saved/'report')
   shutil.move(p,saved/p.name)
   b.driver.run(R/'load',p,'hardened',i,b.PINS)
  b.analyze(d)
