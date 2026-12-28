from pathlib import Path
from paper_v2 import collect as c,checks
from irq_paper_v2 import jobs
import json,os
R=Path(__file__).resolve().parent
os.sched_setaffinity(0,{46,47})
for case in ['E1-routing','E3-sequence','E4-integrity','E5-state-machine']:
 for tag,g,args in jobs(case,0):
  path=R/'regression'/case/tag
  c.capture(R/'route',path,g,*args)
  checks.boot(path,json.loads((path/'raw.json').read_text()))
  print(case,'PASS',flush=True)
