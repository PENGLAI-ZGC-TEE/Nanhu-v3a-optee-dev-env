#!/usr/bin/env python3
"""Isolated E9 follow-up. Run from the development repository."""
import argparse
import json
import os
from pathlib import Path
import platform
import random
import sys

from e9.model import build, DEFAULT, HERE, ROOT, put, sha
from e9.collect import capture, profile, SEED, SLOTS


def collect(out, model, cpus):
    if len(set(cpus)) != 3 or not set(cpus) <= os.sched_getaffinity(0):
        raise ValueError('Choose three distinct available CPUs: IO, vCPU, driver')
    siblings = [Path(f'/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list').read_text().strip()
                for c in cpus]
    if len(set(siblings)) != 3:
        raise ValueError('Choose separate physical cores')
    os.sched_setaffinity(0,{cpus[2]})
    groups=['baseline','hardened']
    models={k:profile(model,k) for k in groups}
    for key in ('tee','qemu','linux','overlay'):
        if len({m['images'][key]['sha256'] for m in models.values()})!=1:
            raise ValueError('inconsistent '+key)
    order=[groups,groups[::-1]]*12
    random.Random(SEED+1).shuffle(order)
    out.mkdir(parents=True)
    inputs=[HERE/x for x in ('collect.py','model.py','trace.h')]
    inputs.extend([Path(__file__),model/'compile.json',ROOT/'scripts/paper_v2/collect.py',
                   ROOT/'scripts/run_irq_security.py',ROOT/'rootfs/usr/bin/xtest'])
    put(out/'plan.json',dict(cpus=cpus,siblings=siblings,seed=SEED,order=order,models=models,
        host=platform.platform(),python=sys.version,slots=SLOTS,bytes=1024,n=200,
        primary='SHA256 three/zero, boot-wise median percentage change in xtest mean',
        hashes={str(p.resolve().relative_to(ROOT)):sha(p) for p in inputs}))
    for i,arms in enumerate(order):
        for group in arms:
            capture(model,out/f'{i:02}-{group}',group,i,cpus)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['build','run','report','verify'])
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--model',type=Path,default=ROOT/'build/e9/model01')
    parser.add_argument('--base',type=Path,default=DEFAULT)
    parser.add_argument('--cpus',type=int,nargs=3,default=[24,23,25])
    a=parser.parse_args()
    out=a.out.resolve()
    if a.action=='build':
        build(out,a.base.resolve())
    elif a.action=='run':
        collect(out,a.model.resolve(),a.cpus)
    else:
        from e9.report import publish
        publish(out,a.action=='verify')


if __name__=='__main__':
    main()
