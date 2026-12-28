import quiet
from paper_v2 import collect as c,checks
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os,json,itertools,random
R=Path(__file__).resolve().parent
order=list(itertools.permutations('BS'))*5
random.Random(728).shuffle(order)
jobs=[('storage',[i],2*i) for i in range(10)]+[('xtest',list(range(i,10,3)),p) for i,p in enumerate([20,22,26])]
for name in ['storage','xtest']:
 D=R/('E9-'+name)
 D.mkdir()
 c.put(D/'plan.json',dict(order=order,jobs=[j for j in jobs if j[0]==name],models={g:c.profile(R/'sizes',g) for g in 'BS'}))
def run(x):
 name,blocks,p=x
 os.sched_setaffinity(0,{p,p+1})
 for i in blocks:
  for g in order[i]:
   path=R/('E9-'+name)/f'{i:02}-{g}'
   c.capture(R/'sizes',path,g,c.business,i,g,name=='storage')
   checks.boot(path,json.loads((path/'raw.json').read_text()))
   print(name,path.name,'PASS',flush=True)
with ThreadPoolExecutor(len(jobs)) as pool:list(pool.map(run,jobs))
