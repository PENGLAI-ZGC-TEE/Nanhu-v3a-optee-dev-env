"""Paired E9 collection, one VM at a time. All traces are guest time ticks."""
import itertools
import os
from pathlib import Path
import random
import struct
import time
import traceback

from paper_v2.build import put
from paper_v2.collect import Lab, profile

COMMANDS = {'SHA256':'--hash-perf -a SHA256', 'AES-CBC':'--aes-perf -c AES -m CBC -k 128'}
SLOTS = list(range(16, 182, 15))
DOSES = {0:(), 3:(1,5,9), 12:tuple(range(12))}
SEED = 45201224


def plan(index, group):
    # Two exchangeable zero-dose controls. Each order occurs once per 24 boots.
    perms = list(itertools.permutations(('zero','repeat','three','twelve')))
    random.Random(SEED).shuffle(perms)
    algorithms = list(COMMANDS)
    if index%2:
        algorithms.reverse()
    for a in algorithms:
        yield a, ('base',) if group=='baseline' else perms[(index+(12 if a=='AES-CBC' else 0))%24]


class Trace(Lab):
    def __init__(self,m,out):
        super().__init__(m,out)
        self.trace = m['trace']

    def counter(self):
        return int(self.qtest(f'readq {self.trace:#x}').split()[1],16)

    def rows(self,first,last):
        if not 0 < last-first <= 512:
            raise ValueError((first,last))
        rows=[]
        while first < last:
            start = first % 512
            count = min(32,512-start,last-first)
            command=f'read {self.trace+(1+start)*56:#x} {count*56}'
            raw = bytes.fromhex(self.qtest(command).split()[1][2:])
            rows.extend(struct.iter_unpack('<7Q',raw))
            first+=count
        return rows

    def pins(self, io, cpu, apply=True):
        tid=self.qmp('query-cpus-fast')[0]['thread-id']
        if apply:
            for task in Path(f'/proc/{self.child.pid}/task').iterdir():
                os.sched_setaffinity(int(task.name),{io})
            os.sched_setaffinity(tid,{cpu})
        return dict(vcpu=sorted(os.sched_getaffinity(tid)),
                    io=sorted(os.sched_getaffinity(self.child.pid)),
                    driver=sorted(os.sched_getaffinity(0)))

    def trial(self,algorithm,n,dose):
        cmd = f'xtest {COMMANDS[algorithm]} -s 1024 -w 0 -l 1 -v -n {n}'
        row = dict(algorithm=algorithm,n=n,dose=dose,cmd=cmd,slots=[],before=self.status())
        first=self.counter()
        self.child.sendline(cmd+'; echo __SEC_RC__$?')
        self.child.expect(r'Starting test:[^\r\n]+\r',timeout=20)
        row['banner']=self.child.match[0].strip()
        # Gate by committed guest commands, not by a delay after the banner.
        # Each arm uses the same polling loop and one MMIO transaction per slot.
        if n==200:
            deadline=time.monotonic()+5
            for i,target in enumerate(SLOTS):
                while (done:=self.counter()-first)<target:
                    if time.monotonic()>deadline:
                        raise TimeoutError((algorithm,dose,target,done))
                    time.sleep(.002)
                if i in DOSES[dose]:
                    self.seq+=1
                    self.inject(45,self.seq)
                    seq=self.seq
                else:
                    self.readl(0x30003004)  # non-destructive IRQGEN counter read
                    seq=0
                row['slots'].append([target,done,seq])
        self.child.expect(r'__SEC_RC__(\d+)',timeout=15)
        row['output']=self.child.before
        row['rc']=int(self.child.match[1])
        self.child.expect('# ')
        last=self.counter()
        row.update(first=first,last=last,rows=self.rows(first,last),after=self.status())
        return row


def capture(model,path,group,index,cpus):
    path.mkdir(parents=True)
    m=profile(model,group)
    raw=dict(model=m,index=index,group=group,trials=[],started=time.time(),load=os.getloadavg())
    g=Trace(m,path)
    try:
        g.boot()
        raw['affinity']=g.pins(*cpus[:2])
        for alg,arms in plan(index,group):
            for arm in ('warmup',*arms):
                row=g.trial(alg,20 if arm=='warmup' else 200,{'three':3,'twelve':12}.get(arm,0))
                row['arm']=arm
                raw['trials'].append(row)
                put(path/'checkpoint.json',raw)
                if row['rc'] or row['after']['events']!=g.seq:
                    raise RuntimeError((row['rc'],row['after'],g.seq))
        raw['affinity_end']=g.pins(*cpus[:2],apply=False)
    except Exception:
        raw['error']=traceback.format_exc()
        raise
    finally:
        g.close()
        raw['ended']=time.time()
        put(path/'raw.json',raw)
    print(path.name,'collected',round(raw['ended']-raw['started'],1),flush=True)
