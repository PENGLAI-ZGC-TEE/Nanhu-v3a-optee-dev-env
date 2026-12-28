"""Pair normal and secure paths with identical QEMU timestamp boundaries."""
import os
import sys
import time
import random
from pathlib import Path
from .counter import COUNT, MODEL
from .zero import PINS
from paper_v2.collect import Lab, event, profile, ROOT, put, sha
from paper_v2.checks import route
from e9.collect import Trace

SEED=72602
WARM=10
N=100


def schedule(n):
    order=[('baseline',44),('baseline',45),('hardened',44),('hardened',45)]*(n//4)
    random.Random(SEED).shuffle(order)
    return order


def collect(out,counting=False,n=8):
    out.mkdir(parents=True)
    # The instruction-counter run only boots the secure IRQ implementation.
    groups = ['hardened'] if counting else ['baseline', 'hardened']
    models={g:profile(MODEL,g) for g in groups}
    for k in ('linux','tee','overlay','qemu'):
        if len({m['images'][k]['sha256'] for m in models.values()})!=1:
            raise ValueError(k)
    if counting:
        for m in models.values():
            m['images']['qemu']=dict(path=str((COUNT/'qemu').relative_to(ROOT)),sha256=sha(COUNT/'qemu'))
    os.sched_setaffinity(0,{PINS[2]})
    order=schedule(n)
    put(out/'plan.json',dict(counting=counting,order=order,pins=PINS,models=models,n=N,warmup=WARM,
         primary='T0..T6 per boot median; separate counting runs T1..T6 only',
         hashes={p:sha(ROOT/p) for p in ['scripts/irqcost/routes.py','scripts/irqcost/counter.py',
                'scripts/paper_v2/collect.py','scripts/e9/collect.py','scripts/run_irq_security.py']}))
    for i,(first,irq0) in enumerate(order):
        for group in sorted(models,key=lambda x:x!=first):
            if counting and group=='baseline':
                continue
            path=out/f'{i:02}-{group}'
            path.mkdir()
            g=Lab(models[group],path)
            r=dict(start=time.time(),raw=[])
            try:
                g.boot()
                r['affinity']=Trace.pins(g,*PINS[:2])
                # Silence routine serial printing during timing; kernel ring still records IRQ44.
                r['console']=g.command('echo 1 > /proc/sys/kernel/printk && cat /proc/sys/kernel/printk')
                with (path/'qemu.log').open() as log:
                    for world in ([0] if group=='baseline' else [0,1]):
                        if world:
                            g.begin()
                        for irq in ([44] if group=='baseline' else [irq0,89-irq0]):
                            for j in range(WARM+N):
                                event(g,r,log,world,irq,j)
                                route(r['raw'][-1],world,irq)
                        if world:
                            r['workload']=g.end()
                r['status']=g.status()
                r['last']=Trace.pins(g,*PINS[:2],apply=False)
            finally:
                g.close()
                r['end']=time.time()
                put(path/'raw.json',r)
            print(path.name,len(r['raw']),round(r['end']-r['start'],2),flush=True)


if __name__=='__main__':
    collect(Path(sys.argv[1]).resolve(),sys.argv[2]=='count',int(sys.argv[3]))
