"""Separate IRQ45 placement sensitivity run. Never pool with the primary run."""
from pathlib import Path
import json,sys,os,csv
from collections import defaultdict
from irq_paper_v2 import jobs
from paper_v2 import collect as c,checks,report
d=Path(sys.argv[1]).resolve()
p=json.loads((d/'e72/pins.json').read_text())
mask={p['io'],p['vcpu']}
os.sched_setaffinity(0,mask)
dst=d/'mask_check'
replay=sys.argv[2:]==["--replay"]
if not replay: dst.mkdir()
if not replay: c.put(dst/'mask.json',dict(cpus=sorted(os.sched_getaffinity(0))))
assert set(json.loads((dst/'mask.json').read_text())['cpus'])==mask
data=defaultdict(dict)
for i in range(10):
    for tag,g,args in jobs('E8-latency',i):
        path=dst/'E8-latency'/tag
        if not replay: c.capture(d/'e72/route',path,g,*args)
        raw=json.loads((path/'raw.json').read_text())
        checks.boot(path,raw)
        assert raw['model']==json.loads((d/'e72/E8-latency'/tag/'raw.json').read_text())['model']
        data['E8-latency'][tag]=raw
tabs=report.results(data,[])
for key in ['samples','latency']:
    with (dst/(key+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(tabs[key][0]))
        w.writeheader()
        w.writerows(tabs[key])
print('mask check PASS')
