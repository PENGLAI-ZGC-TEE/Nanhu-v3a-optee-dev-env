"""E7.3-D v4. Default QEMU clock, randomized complete blocks within xtest."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import random
import shutil
import tempfile
import time
import traceback

from .standard import CASES, N, MODEL, order, measured, Guest as Original
from e9.check import require
from paper_v2.build import put, sha
from paper_v2.collect import profile

PINS=((16,18,17),(47,49,48),(26,27,25))
LABELS=('zero','sham','1','2','4','8','16')
TARGETS=tuple(range(20,81,4))
FIRST=40
LENGTH=100
BOOTS=12
PLAN=dict(clock='default',cases=CASES,labels=LABELS,targets=TARGETS,pins=PINS,
          first=FIRST,length=LENGTH,boots=BOOTS,
          primary='per batch median of 7 within-block Theil-Sen slopes in percentage points per IRQ/100 calls',
          secondary='signed observed dose contrasts vs mean of two zeros per block; median within batch and across boots',
          validity='complete windows, matching logs, clean execution; no sign-dependent rejection')


def sequence(i,case):
    rng=random.Random(291230+i*100+list(CASES).index(case))
    labels=list(LABELS)
    rng.shuffle(labels)
    for offset in rng.sample(range(7),7):
        yield from labels[offset:]+labels[:offset]


def pulses(label):
    n=int(label) if label.isdigit() else 0
    return {(2*k+1)*16//(2*n) for k in range(n)}


class Guest(Original):
    def trial(self,i,case):
        cmd='xtest '+CASES[case]
        r=dict(case=case,cmd=cmd,before=self.status(),windows=[])
        start=self.counter()
        self.child.sendline(cmd+'; echo __SEC_RC__$?')
        deadline=time.monotonic()+90

        def progress(target):
            while (done:=self.counter()-start-1)<target:
                if time.monotonic()>deadline:
                    raise TimeoutError((case,target,done))
                time.sleep(.006 if done<=0 else .00032)
            return done

        for j,label in enumerate(sequence(i,case)):
            pos=FIRST+LENGTH*j
            w=dict(label=label,slots=[])
            active=pulses(label)
            for k,target in enumerate(TARGETS):
                done=progress(pos+target)
                seq=0
                if k in active:
                    self.seq+=1
                    self.inject(45,self.seq)
                    seq=self.seq
                else:
                    self.readl(0x30003004)
                w['slots'].append([done,seq])
            w['at']=progress(pos+LENGTH+2)
            require(w['at']-pos<500,'ring overrun')
            addr=start+1+pos
            w['begin']=self.rows(addr,addr+1)[0][0]
            w['finish']=self.rows(addr+LENGTH,addr+LENGTH+1)[0][0]
            r['windows'].append(w)
        self.child.expect(r'__SEC_RC__(\d+)',timeout=30)
        output=self.child.before
        require(int(self.child.match[1])==0,case+' exit')
        self.child.expect('# ')
        end=self.counter()
        require(end-start==N+1,'invoke count')
        r.update(first=start,last=end,us=measured(case,output),after=self.status())
        require(r['after']['events']==self.seq and not r['after']['unexpected_events'],'trusted count')
        return r


def collect(out,i,cases):
    pins=PINS[i%len(PINS)]
    os.sched_setaffinity(0,{pins[2]})
    m=profile(MODEL,'hardened')
    dest=out/f'{i:02}'
    dest.mkdir()
    raw=dict(block=i,model=m,trials=[],started=time.time())
    with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='e73d4-') as tmp:
        path=Path(tmp)
        g=Guest(m,path)
        try:
            g.boot()
            raw['pins']=g.pins(*pins[:2])
            tid=g.qmp('query-cpus-fast')[0]['thread-id']
            sched=Path(f'/proc/{g.child.pid}/task/{tid}/schedstat')
            for case in cases:
                before=list(map(int,sched.read_text().split()))
                row=g.trial(i,case)
                row['sched_delta']=[a-b for a,b in zip(map(int,sched.read_text().split()),before)]
                raw['trials'].append(row)
                put(dest/'partial.json',raw)
                print(i,case,row['us'],flush=True)
            raw['pins_end']=g.pins(*pins[:2],apply=False)
        except Exception:
            raw['error']=traceback.format_exc()
            raise
        finally:
            g.close()
            raw['ended']=time.time()
            put(dest/'raw.json',raw)
            for f in path.iterdir():
                shutil.copyfile(f,dest/f.name)
            (dest/'partial.json').unlink(missing_ok=True)


def lane(out,k):
    for i in range(k,BOOTS,len(PINS)):
        collect(out,i,order(tuple(CASES),i))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    a=parser.parse_args()
    a.out.mkdir(parents=True)
    put(a.out/'plan.json',dict(design=PLAN,driver=sha(Path(__file__)),model=profile(MODEL,'hardened')))
    with ProcessPoolExecutor(len(PINS)) as pool:
        jobs=[pool.submit(lane,a.out,k) for k in range(len(PINS))]
        for j in jobs:
            j.result()
