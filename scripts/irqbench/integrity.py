"""Known-answer checks with IRQ44, IRQ45, both alternating, or no injected IRQ."""
import os
import random
import struct
import time
import traceback
from e9.collect import Trace
from .load import CPUS, SEED
from .pta import MODEL, ROOT, profile, put, sha

OUT = ROOT/'build/irqbench/integrity01'
TARGETS = list(range(100,1900,150))
ARMS = ['zero','normal','secure','mixed']


def design():
    rng = random.Random(SEED+1)
    order = []
    for _ in range(3):
        labels = ARMS.copy()
        rng.shuffle(labels)
        rows = [[labels[(i+j)%4] for j in (0,1,3,2)] for i in range(4)]
        rng.shuffle(rows)
        order.extend(rows)
    return [[(alg,order[(i+k)%12][j]) for j in range(4)
             for k,alg in enumerate(['SHA256','AES-CBC'])] for i in range(12)]


def source(arm, index, slot):
    return dict(zero=0,normal=44,secure=45,mixed=44+(index+slot)%2)[arm]


def boot(out,i,m,order):
    path=out/f'{i:02}'
    path.mkdir()
    g=Trace(m,path)
    r=dict(trials=[],started=time.time())
    try:
        g.boot()
        r['affinity']=g.pins(*CPUS[:2])
        r['initial']=g.status()
        for alg,arm in order:
            row=dict(algorithm=alg,arm=arm,slots=[])
            r['trials'].append(row)
            g.begin()
            deadline=time.monotonic()+6
            for j,target in enumerate(TARGETS):
                while (count:=g.counter())<target:
                    if time.monotonic()>deadline:
                        raise TimeoutError(count)
                    time.sleep(.0005)
                irq=source(arm,i,j)
                if irq:
                    g.seq+=int(irq==45)
                    g.inject(irq,g.seq if irq==45 else 1)
                else:
                    g.readl(0x30003004)
                row['slots'].append([target,count,irq])
            row['status']=g.end()
            row['count']=g.counter()
            row['windows']=[]
            for j in range(0,2048,128):
                data=g.qtest(f'read {g.trace+16*(1+j):#x} 2048').split()[1]
                row['windows'].extend(struct.iter_unpack('<QQ',bytes.fromhex(data[2:])))
        r['affinity_end']=g.pins(*CPUS[:2],apply=False)
    except Exception:
        r['error']=traceback.format_exc()
        raise
    finally:
        g.close()
        r['ended']=time.time()
        put(path/'raw.json',r)
    print(path.name,round(r['ended']-r['started'],2),flush=True)


def run(out=OUT):
    os.sched_setaffinity(0,{CPUS[2]})
    m=profile(MODEL,'hardened')
    out.mkdir(parents=True)
    files=[ROOT/'scripts/irqbench'/s for s in ['integrity.py','pta.py','trial.h']]
    put(out/'plan.json',dict(model=m,cpus=CPUS,order=design(),targets=TARGETS,
        checks='2048 equal results per trial, exact delivery and context, each active IRQ type overlaps a provider call per trial',
        hashes={str(p.relative_to(ROOT)):sha(p) for p in files+[MODEL/'compile.json']}))
    for i,order in enumerate(design()):
        boot(out,i,m,order)


if __name__=='__main__':
    run()
