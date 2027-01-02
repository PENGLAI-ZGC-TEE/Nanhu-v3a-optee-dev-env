"""Joint E7.3-B2 / E7.3-D collection with one shared S control."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import traceback
from . import standard as s
from .unified_model import OUT

PAIRS=12


def order(i):
    # Each case order appears once in each B/S order.
    return 'BS' if i<6 else 'SB'


def schedule(i,arm):
    for k in s.order(tuple(s.CASES),i):
        ds=s.order(s.DOSES,i+list(s.CASES).index(k))
        if i>=6:
            ds=ds[::-1]
        for d in [0,*ds,0]:
            if arm=='S' or not d:
                yield k,d


def plan():
    models={g:s.profile(OUT,g) for g in 'BS'}
    b,h=(models[g] for g in 'BS')
    s.require({k for k in b['images'] if b['images'][k]['sha256']!=h['images'][k]['sha256']}
              =={'qemu','firmware','dtb'},'unexpected model difference')
    s.require(b['trace']==h['trace'] and b['snapshot']==h['snapshot'],'observation symbols')
    return dict(models=models,clock='default',metric='xtest mean us, 5000 calls',
                reference='median of three zero means within pair, system and case; one shared S value',
                statistic='median of 12 signed paired percentages, bootstrap 10000, seed 72603',
                pins=[list(p) for p in s.PINS],commands=s.CASES,targets=list(s.TARGETS),
                driver=s.sha(Path(__file__)),standard=s.sha(Path(s.__file__)),link=s.sha(OUT/'link.json'),
                pairs=[{g:[list(x) for x in schedule(i,g)] for g in 'BS'} for i in range(PAIRS)])


def pair(out,i,models):
    io,cpu,driver=s.PINS[i]
    os.sched_setaffinity(0,{driver})
    for arm in order(i):
        m=models[arm]
        dest=out/f'{i:02}-{arm}'
        dest.mkdir()
        r=dict(block=i,arm=arm,model=m,started=time.time(),trials=[])
        with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='e73pair-') as tmp:
            p=Path(tmp)
            g=s.Guest(m,p)
            try:
                g.boot()
                r['pins']=g.pins(io,cpu)
                tid=g.qmp('query-cpus-fast')[0]['thread-id']
                sched=Path(f'/proc/{g.child.pid}/task/{tid}/schedstat')
                with (p/'trials.jsonl').open('x') as f:
                    for case,d in schedule(i,arm):
                        before=list(map(int,sched.read_text().split()))
                        t=g.trial(case,d)
                        t['sched_delta']=[x-y for x,y in zip(map(int,sched.read_text().split()),before)]
                        r['trials'].append(t)
                        f.write(json.dumps(t)+'\n')
                        f.flush()
                        print(i,arm,case,d,t['us'],flush=True)
                r['pins_end']=g.pins(io,cpu,apply=False)
            except Exception:
                r['error']=traceback.format_exc()
                raise
            finally:
                g.close()
                r['ended']=time.time()
                s.put(dest/'raw.json',r)
                for f in p.iterdir():
                    shutil.copyfile(f,dest/f.name)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    a=parser.parse_args()
    meta=plan()
    a.out.mkdir(parents=True)
    s.put(a.out/'plan.json',meta)
    with ProcessPoolExecutor(PAIRS) as pool:
        jobs=[pool.submit(pair,a.out,i,meta['models']) for i in range(PAIRS)]
        for job in jobs:
            job.result()
