"""Run only the pre-existing zero injection workloads, with observation or controls."""
import os, time, sys, random, itertools
from .build import OUT, ROOT, MODEL, put, sha
from irqcost.zero import PINS, MODEL as E9, COMMANDS, profile, Trace, SLOTS

def run(out,control):
    out.mkdir(parents=True)
    os.sched_setaffinity(0,{PINS[2]})
    models={g:profile(E9,g) for g in ('baseline','hardened')}
    if control:
        models['checks']=profile(E9,'baseline')
        p=OUT/'checks/platform/generic/firmware/fw_jump.bin'
        models['checks']['images']['firmware']=dict(path=str(p.relative_to(ROOT)),sha256=sha(p))
    else:
        p=OUT/'q1/qemu'
        for m in models.values():
            m['images']['qemu']=dict(path=str(p.relative_to(ROOT)),sha256=sha(p))
    order=list(itertools.product(itertools.permutations(models),COMMANDS))*(1 if control else 2)
    random.Random(72604).shuffle(order)
    put(out/'plan.json',dict(order=order,models=models,pins=PINS,control=control,
        slots=SLOTS,primary='paired block means of 2 x 200, zero dose; observer only uses interior gaps',
        hashes={str(p.relative_to(ROOT)):sha(p) for p in [ROOT/'scripts/pmpcost/collect.py',ROOT/'scripts/e9/collect.py',ROOT/'scripts/pmpcost/build.py']}))
    for i,(groups,alg) in enumerate(order):
        for group in groups:
            path=out/f'{i:02}-{group}'
            path.mkdir()
            os.environ['PMP_LOG']=str(path/'pmp.csv')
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
    run(OUT/sys.argv[1],sys.argv[2]=='control')
