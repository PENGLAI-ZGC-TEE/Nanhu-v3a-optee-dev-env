"""Same E9 workload and order on both archived configurations."""
import random
import time
import os
import json
import sys
from pathlib import Path
from e9.collect import Trace, COMMANDS, SLOTS, profile
from paper_v2.build import ROOT, put, sha

PINS=[24,23,25]
MODEL=ROOT/'build/e9/model01'
SEED=72601


def design():
    pairs=[(g,a) for g in ('baseline','hardened') for a in COMMANDS]*3
    random.Random(SEED).shuffle(pairs)
    return pairs


def capture(out):
    out.mkdir(parents=True)
    os.sched_setaffinity(0,{PINS[2]})
    models={g:profile(MODEL,g) for g in ('baseline','hardened')}
    for key in ('qemu','tee','linux','overlay'):
        if len({m['images'][key]['sha256'] for m in models.values()})!=1:
            raise RuntimeError(key)
    put(out/'plan.json',dict(order=design(),seed=SEED,models=models,pins=PINS,slots=SLOTS,
         primary='paired median percent of mean of two xtest means per boot, 10000 resamples',
         protocol='per algorithm 20 warmup, 2 x 200, no injection, 12 control reads per batch',
         hashes={s:sha(ROOT/s) for s in ['scripts/irqcost/zero.py','scripts/e9/collect.py',
                  'scripts/paper_v2/collect.py','scripts/run_irq_security.py']}))
    for i,(first,alg) in enumerate(design()):
        for group in sorted(models,key=lambda k:k!=first):
            path=out/f'{i:02}-{group}'
            path.mkdir()
            g=Trace(models[group],path)
            r=dict(start=time.time(),trials=[])
            try:
                g.boot()
                r['affinity']=g.pins(*PINS[:2])
                for name in sorted(COMMANDS,key=lambda k:k!=alg):
                    for n in [20,200,200]:
                        t=g.trial(name,n,0)
                        r['trials'].append(t)
                        if t['rc'] or t['after']['events']:
                            raise RuntimeError(path)
                r['last']=g.pins(*PINS[:2],apply=False)
            finally:
                g.close()
                r['end']=time.time()
                put(path/'raw.json',r)
            print(path.name,round(r['end']-r['start'],2),flush=True)


if __name__=='__main__':
    capture(Path(sys.argv[1]).resolve())
