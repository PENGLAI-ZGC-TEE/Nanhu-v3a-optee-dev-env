"""Single-process paired IRQ45 study. Run as python -m irqbench.balanced run|report MODEL OUT."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback
import numpy as np
from . import load, driver, audit, report
from .confirmed import Confirmed
from paper_v2.build import put, sha, ROOT
from paper_v2.collect import profile

PINS = [20, 21, 22]
# Leave time at both ends, with 50 commands after the final target.
TARGETS = [9 + 3*i for i in range(48)]
BASE_PLAN = load.plan


def schedule(index, group):
    for algorithm, order in BASE_PLAN(index, group):
        # Reverse position and use the same poll count in each condition.
        yield algorithm, tuple(order) + tuple(reversed(order))


class Paced(Confirmed, driver.Trace):
    pass


def configure():
    # Local to this CLI process. Keep archived experiment scripts unchanged.
    driver.SLOTS = audit.SLOTS = TARGETS
    driver.plan = audit.plan = schedule
    driver.Trace = Paced
    audit.CPUS = PINS


def capture(model, out):
    out.mkdir(parents=True)
    os.sched_setaffinity(0, {PINS[2]})
    modules = [sys.modules[__name__], load, driver, audit, sys.modules[Confirmed.__module__],
               sys.modules[driver.Base.__module__], sys.modules[audit.check_qtest.__module__]]
    files = [Path(m.__file__).resolve() for m in modules]
    put(out/'plan.json', dict(models={'hardened':profile(model,'hardened')}, cpus=PINS,
        slots=TARGETS, order=[list(schedule(i,'hardened')) for i in range(12)],
        primary='48 vs 0, mean of mirrored pair per dose then median paired percent across boots',
        hashes={str(p.relative_to(ROOT)):sha(p) for p in files}))
    for i in range(12):
        path = out/f'{i:02}-hardened'
        try:
            driver.run(model, path, 'hardened', i, PINS)
        except Exception:
            traceback.print_exc()


def analyze(out):
    meta = audit.read_plan(out)
    audit.require(meta['slots']==TARGETS and meta['order']==json.loads(json.dumps(
        [list(schedule(i,'hardened')) for i in range(12)])), 'schedule')
    report.DEST = out/'report'
    report.DEST.mkdir(exist_ok=True)
    events, trials, pairs, checks = [], [], [], []
    end = 0
    for i in range(12):
        try:
            t, p, ops, start, finish = audit.replay(out/f'{i:02}-hardened',meta)
            audit.require(end<=start<finish and len(p)==372 and len(ops)==4800, 'coverage')
            end = finish
            trials.extend(t)
            events.extend(p)
            checks.append(dict(block=i,result='PASS',reason=''))
        except Exception as ex:
            checks.append(dict(block=i,result='FAIL',reason=str(ex)[:240]))
            continue
        for alg in report.ALGS:
            arms = {dose:[v['xtest_us'] for v in t if v['algorithm']==alg and v['pulses']==dose]
                    for dose in load.DOSES}
            audit.require(all(len(x)==2 for x in arms.values()), 'mirror coverage')
            base = np.mean(arms[0])
            for dose,(a,b) in arms.items():
                pairs.append(dict(block=i,algorithm=alg,dose=dose,first=a,second=b,zero=base,
                    pct=100*((a+b)/(2*base)-1),repeat_pct=100*(b/a-1)))
    report.write('audit',checks)
    if not pairs:
        raise ValueError('no valid boots')
    for name,rows in [('trials',trials),('events',events),('pairs',pairs)]:
        report.write(name,rows)
    summary = []
    for alg in report.ALGS:
        for dose in load.DOSES:
            rows=[v for v in pairs if v['algorithm']==alg and v['dose']==dose]
            values=np.array([v['pct' if dose else 'repeat_pct'] for v in rows])
            rng=np.random.default_rng(load.SEED)
            idx=rng.integers(len(rows),size=(10000,len(rows)))
            lo,hi=np.percentile(np.median(values[idx],axis=1),[2.5,97.5])
            summary.append(dict(algorithm=alg,dose=dose,contrast='dose/zero' if dose else 'zero2/zero1',
                n=len(rows),pct=np.median(values),low=lo,high=hi,negative=sum(values<0),
                mad=np.median(abs(values-np.median(values)))))
    report.write('summary',summary)
    audit.require(len(trials)==288,'incomplete study; valid boots only')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action',choices=['run','report'])
    ap.add_argument('model',type=Path)
    ap.add_argument('out',type=Path)
    args=ap.parse_args()
    configure()
    if args.action=='run':
        capture(args.model.resolve(),args.out.resolve())
    analyze(args.out.resolve())


if __name__=='__main__':
    main()
