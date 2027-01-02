"""E7.3-D. Use the committed OP-TEE command count, not the xtest banner."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import re
import time
import traceback

from e9.collect import Trace
from e9.check import require
from irqbench.confirmed import Confirmed
from paper_v2.build import ROOT, put, sha
from paper_v2.collect import profile

CASES = {
    '2001': '-t benchmark 2001',
    '2002': '-t benchmark 2002',
    '2011': '-t benchmark 2011',
    '2012': '-t benchmark 2012',
    'AES-GCM': '--aes-perf -c AES -m GCM -k 128 -s 1024 -w 2 -l 1 -v -n 5000',
    'HMAC-SHA256': '--hash-perf -a HMAC_SHA256 -s 1024 -w 2 -l 1 -v -n 5000',
}
DOSES = (0, 50, 100, 200, 400, 800)
TARGETS = tuple(range(100, 4900, 6))
N = 5000
MODEL = ROOT/'build/e7priority/load'
PINS = [(i,i+1,i+2) for i in (1,5,9,13,17,21,29,33,37,41,45,49)]


def order(values, i):
    return [values[(i+j)%6] for j in (0,1,5,2,4,3)]


def schedule(i):
    for j, case in enumerate(order(tuple(CASES), i)):
        doses = order(DOSES, i + list(CASES).index(case) + 3*(i//6))
        for dose in doses + doses[::-1]:
            yield case, dose


def active(dose):
    return {(2*k+1)*len(TARGETS)//(2*dose) for k in range(dose)}


def measured(case, output):
    if case.isdigit():
        require('benchmark_'+case+' OK' in output and '1 test case of which 0 failed' in output, case)
    else:
        require('loops=5000' in output and 'size=1024 bytes' in output and
                ('GCM, encrypt, keysize=128' if case=='AES-GCM' else 'HMAC_SHA256,') in output, case)
    values = re.findall(r'mean=([\d.]+)us .*?\(([\d.]+)MiB/s\)', output)
    require(len(values)==1, 'missing or duplicate mean')
    us, speed = map(float,values[0])
    size = 4096 if case=='2002' else 1024
    require(abs(us*speed*1.048576-size)<1, 'throughput and input size')
    return us


class Guest(Confirmed, Trace):
    def trial(self, case, dose):
        cmd = 'xtest '+CASES[case]
        r = dict(case=case, dose=dose, cmd=cmd, before=self.status(), slots=[])
        start = self.counter()
        self.child.sendline(cmd+'; echo __SEC_RC__$?')
        deadline = time.monotonic()+75
        pulses = active(dose)
        for i,target in enumerate(TARGETS):
            # The first invoke sets up the operation. Skip it and the first
            # 100 measured calls. Snapshot the first measured row before wrap.
            while (done:=self.counter()-start-1)<target:
                if time.monotonic()>deadline:
                    raise TimeoutError((case,dose,target,done))
                time.sleep(.005 if done<=0 else .00045)
            if i==0:
                require(done<512, 'first trace overwritten')
                r['begin'] = self.rows(start+1,start+2)[0][0]
            require(done<N, 'slot outside measurement')
            if i in pulses:
                self.seq+=1
                self.inject(45,self.seq)
            else:
                self.readl(0x30003004)
            r['slots'].append([done, self.seq if i in pulses else 0])
        self.child.expect(r'__SEC_RC__(\d+)', timeout=30)
        output=self.child.before
        require(int(self.child.match[1])==0, case+' exited with error')
        self.child.expect('# ')
        end=self.counter()
        require(end-start==N+1, ('invoke count',case,end-start))
        r.update(first=start,last=end,finish=self.rows(end-1,end)[0][3],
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
                row=g.trial(case,dose)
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
    put(a.out/'plan.json',dict(cases=CASES,targets=TARGETS,pins=PINS,model=profile(MODEL,'hardened'),
        schedule=[list(schedule(i)) for i in range(12)],driver=sha(Path(__file__)),workers=a.workers))
    with ProcessPoolExecutor(a.workers) as pool:
        list(pool.map(run,[(a.out,i) for i in range(12)]))
