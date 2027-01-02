"""E7.3-D v3. Fixed icount, long matched windows inside the same xtest run."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import time
import traceback

from .standard import CASES, N, MODEL, PINS, order, measured, Guest as Original
from e9.check import require
from paper_v2.build import put, sha
from paper_v2.collect import profile

DOSES = (0, 20, 40, 80, 160, 320)
TARGETS = tuple(range(430, 2030, 5))
STRIDE, OFFSET, LENGTH = 2500, 250, 2000
BOOTS = 12
CLOCK = ['-icount','shift=1,sleep=off']
ESTIMATOR = 'signed change per pair, median across 12 boots; report negative counts at every dose'
PLAN = dict(clock=CLOCK, doses=DOSES, length=LENGTH, offset=OFFSET, stride=STRIDE,
            endpoints=['signed window change', 'trap to return ticks per event'],
            rejection='only instrumentation or integrity failure, never sign')


def schedule(i):
    for case in order(tuple(CASES), i):
        for dose in order(DOSES, i+list(CASES).index(case)+3*(i//6)):
            yield case, dose


def arms(i,case,dose):
    # Matching boots i and i+6 reverse the two arms for each cell.
    first=(i//6+i+list(CASES).index(case)+DOSES.index(dose))%2
    return [first,1-first]


def active(dose):
    return {(2*k+1)*len(TARGETS)//(2*dose) for k in range(dose)}


class Guest(Original):
    extra_qemu_args=CLOCK

    def trial(self, boot, case, dose):
        cmd = 'xtest '+CASES[case]
        r = dict(case=case, dose=dose, cmd=cmd, before=self.status(), windows=[])
        start = self.counter()
        self.child.sendline(cmd+'; echo __SEC_RC__$?')
        deadline = time.monotonic()+150

        def wait(target):
            while (done:=self.counter()-start-1)<target:
                if time.monotonic()>deadline:
                    raise TimeoutError((case,dose,target,done))
                time.sleep(.005 if done<=0 else .00045)
            return done

        for j,arm in enumerate(arms(boot,case,dose)):
            offset=j*STRIDE
            w=dict(arm=arm,slots=[])
            idx=start+1+offset+OFFSET
            w['start_at']=wait(offset+OFFSET+5)
            require(w['start_at']-offset-OFFSET<450,'start overrun')
            w['begin']=self.rows(idx,idx+1)[0][0]
            pulses=active(dose*arm)
            for i,target in enumerate(TARGETS):
                done=wait(offset+target)
                seq=0
                if i in pulses:
                    self.seq+=1
                    self.inject(45,self.seq)
                    seq=self.seq
                else:
                    self.readl(0x30003004)
                w['slots'].append([done,seq])
            w['at']=wait(offset+OFFSET+LENGTH+2)
            require(w['at']-offset-OFFSET-LENGTH<450,'finish overrun')
            w['finish']=self.rows(idx+LENGTH,idx+LENGTH+1)[0][0]
            r['windows'].append(w)
        self.child.expect(r'__SEC_RC__(\d+)', timeout=30)
        output=self.child.before
        require(int(self.child.match[1])==0, case+' exited with error')
        self.child.expect('# ')
        end=self.counter()
        require(end-start==N+1, ('invoke count',case,end-start))
        r.update(first=start,last=end,
                 us=measured(case,output),after=self.status())
        require(r['after']['events']==self.seq and not r['after']['unexpected_events'], 'trusted count')
        return r


def run(args):
    out,i=args
    path=out/f'{i:02}'
    path.mkdir()
    pins=PINS[i%len(PINS)]
    os.sched_setaffinity(0,{pins[2]})
    m=profile(MODEL,'hardened')
    raw=dict(block=i,model=m,trials=[],started=time.time())
    g=Guest(m,path)
    try:
        g.boot()
        raw['pins']=g.pins(*pins[:2])
        with (path/'trials.jsonl').open('x') as file:
            for case,dose in schedule(i):
                row=g.trial(i,case,dose)
                file.write(json.dumps(row)+'\n')
                file.flush()
                raw['trials'].append(row)
                print(i,case,dose,row['us'],flush=True)
        raw['pins_end']=g.pins(*pins[:2],apply=False)
    except Exception:
        raw['error']=traceback.format_exc()
        traceback.print_exc()
        raise
    finally:
        g.close()
        raw['ended']=time.time()
        put(path/'raw.json',raw)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--workers',type=int,default=12,choices=range(1,13))
    a=parser.parse_args()
    a.out.mkdir(parents=True)
    put(a.out/'plan.json',dict(design=PLAN,estimator=ESTIMATOR,cases=CASES,targets=TARGETS,pins=PINS,model=profile(MODEL,'hardened'),
        schedule=[list(schedule(i)) for i in range(12)],driver=sha(Path(__file__)),workers=a.workers))
    with ProcessPoolExecutor(a.workers) as pool:
        list(pool.map(run,[(a.out,i) for i in range(12)]))
