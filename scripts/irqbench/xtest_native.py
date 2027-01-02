"""Whole xtest runs only. Two flanking controls plus a rotated zero-load run."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import shutil
import tempfile

from . import standard as s

BOOTS=6
PLAN=dict(clock='QEMU default', metric='xtest mean (us)',boots=BOOTS,
          reference='within-boot median of three same-case zero-injection means',
          statistic='median signed percentage across boots; retain negative changes',
          noise='rotated zero vs mean of two flanking zeros',
          cases=s.CASES,targets=list(s.TARGETS),pins=[list(p) for p in s.PINS[:BOOTS]])


def schedule(i):
    for case in s.order(tuple(s.CASES),i):
        yield case,0
        for d in s.order(s.DOSES,i+list(s.CASES).index(case)):
            yield case,d
        yield case,0


def collect(out,i):
    # The original driver supplies all xtest arguments and the IRQ observer.
    # Set the schedule only in this child process.
    s.schedule=schedule
    with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='e73d5-') as tmp:
        path=Path(tmp)
        try:
            s.run((path,i))
        finally:
            shutil.copytree(path/f'{i:02}',out/f'{i:02}')


def plan():
    return dict(design=PLAN,driver=s.sha(Path(__file__)),standard=s.sha(Path(s.__file__)),
                model=s.profile(s.MODEL,'hardened'),
                schedule=[[list(row) for row in schedule(i)] for i in range(BOOTS)])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    args.out.mkdir(parents=True)
    s.put(args.out/'plan.json',plan())
    with ProcessPoolExecutor(BOOTS) as pool:
        jobs=[pool.submit(collect,args.out,i) for i in range(BOOTS)]
        for job in jobs:
            job.result()
