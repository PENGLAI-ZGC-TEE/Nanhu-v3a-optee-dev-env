"""Follow-up: separate boots for REE IRQ44 and IRQ45 with matched snapshot reads."""
import os
import sys
import time
from pathlib import Path
from .routes import MODEL, PINS, WARM, N, schedule
from paper_v2.collect import Lab, event, profile, ROOT, put, sha
from paper_v2.checks import route
from e9.collect import Trace


def capture(out):
    out.mkdir(parents=True)
    model=profile(MODEL,'hardened')
    order=[irq for _,irq in schedule(8)]
    os.sched_setaffinity(0,{PINS[2]})
    put(out/'plan.json',dict(order=order,pins=PINS,models={'hardened':model},n=N,warmup=WARM,
        primary='paired boot P50, T0..T6; matched post-return reads',
        hashes={p:sha(ROOT/p) for p in ['scripts/irqcost/isolated.py','scripts/irqcost/routes.py',
        'scripts/paper_v2/collect.py','scripts/e9/collect.py','scripts/run_irq_security.py']}))
    for i,first in enumerate(order):
        for irq in (first,89-first):
            path=out/f'{i:02}-{irq}'
            path.mkdir()
            g=Lab(model,path)
            r=dict(start=time.time(),raw=[])
            try:
                g.boot()
                r['affinity']=Trace.pins(g,*PINS[:2])
                r['console']=g.command('echo 1 > /proc/sys/kernel/printk && cat /proc/sys/kernel/printk')
                with (path/'qemu.log').open() as log:
                    for j in range(N+WARM):
                        event(g,r,log,0,irq,j)
                        if irq==44:
                            g.snap(1,4)
                        route(r['raw'][-1],0,irq)
                r['status']=g.status()
                r['last']=Trace.pins(g,*PINS[:2],apply=False)
            finally:
                g.close()
                r['end']=time.time()
                put(path/'raw.json',r)
            print(path.name,len(r['raw']),flush=True)


if __name__=='__main__':
    capture(Path(sys.argv[1]).resolve())
