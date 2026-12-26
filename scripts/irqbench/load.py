"""Run with python -m irqbench.load. Adapt the E9 driver in this process only."""
import os
import random
from e9 import collect, check
from paper_v2.build import ROOT, put, sha

OUT = ROOT/'build/irqbench/load01'
MODEL = ROOT/'build/e9/model01'
CPUS = [24,23,25]
SLOTS = [12+int(i*176/47) for i in range(48)]
DOSES = {d:tuple((2*i+1)*24//d for i in range(d)) for d in [0,3,6,12,24,48]}
NAMES = {str(d):d for d in DOSES}
SEED = 451109


def design():
    rng = random.Random(SEED)
    orders = []
    for _ in range(2):
        labels = list(NAMES)
        rng.shuffle(labels)
        rows = [tuple(labels[(i+j)%6] for j in (0,1,5,2,4,3)) for i in range(6)]
        rng.shuffle(rows)
        orders.extend(rows)
    return orders


def plan(index, group):
    assert group=='hardened'
    orders = design()
    algs = list(collect.COMMANDS)[::(-1 if index%2 else 1)]
    for alg in algs:
        yield alg, orders[(index+(3 if alg=='AES-CBC' else 0))%12]


def main():
    os.sched_setaffinity(0,{CPUS[2]})
    OUT.mkdir(parents=True)
    put(OUT/'plan.json',dict(seed=SEED,slots=SLOTS,doses=DOSES,cpus=CPUS,
        order=[list(plan(i,'hardened')) for i in range(12)],
        primary='48 vs 0 xtest mean, paired median percent by boot, 10000 bootstrap',
        models={'hardened':collect.profile(MODEL,'hardened')},
        hashes={p:sha(ROOT/p) for p in ['scripts/irqbench/load.py','scripts/irqbench/driver.py','scripts/e9/collect.py','scripts/e9/check.py']}))
    from .driver import run
    for i in range(12):
        run(MODEL,OUT/f'{i:02}-hardened','hardened',i,CPUS)


if __name__ == '__main__':
    main()
