from irq_paper_v2 import jobs
from paper_v2 import collect as c,checks
from irqcost import routes
from pathlib import Path
import os,json
R=Path(__file__).resolve().parent
M=R/'route'
os.sched_setaffinity(0,{31,32})
for i in range(10):
 for tag,g,args in jobs('E8-latency',i):
  path=R/'E8-latency'/tag
  if not path.exists():c.capture(M,path,g,*args)
  checks.boot(path,json.loads((path/'raw.json').read_text()))
  print(tag,'PASS',flush=True)
routes.MODEL=M
routes.collect(R/'count01',True,8)
