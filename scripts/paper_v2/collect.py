"""Capture raw observations. Verdicts are computed separately from disk."""
import json
import random
import re
import time
import traceback
from pathlib import Path
import sys

import pexpect
from .build import ROOT, put, sha

sys.path.insert(0, str(ROOT/'scripts'))
from run_irq_security import Guest

FIELDS = 'irq ctx ws sec t0 t1 t2 t5 t6 gpr pc privilege satp sie'.split()
STATUS = r'SECURITY_STATUS (\{[^\r\n]+\})'
BENCH = (2001, 2002, 2011, 2012)
STORE = (1001, 1002, 1003)


def profile(model, group):
    p = json.loads((model/group/'manifest.json').read_text())
    for k,v in p['images'].items():
        if sha(ROOT/v['path']) != v['sha256']:
            raise ValueError('Image mismatch '+k)
    return p


class Lab(Guest):
    def __init__(self, m, out):
        super().__init__(m, out)
        self.base = m['snapshot']
        self.child.delaybeforesend = 0.005
        self.seq = 0

    def snap(self, start=0, n=11):
        data = self.qtest(f'read {self.base+8*start:#x} {n*8}').split()[1]
        raw = bytes.fromhex(data[2:])
        if len(raw) != n*8:
            raise ValueError(data)
        return [int.from_bytes(raw[i:i+8],'little') for i in range(0,len(raw),8)]

    def begin(self):
        self.child.sendline('nanhu_irq_security workload; echo __SEC_RC__$?')
        self.child.expect('SECURITY_WORKLOAD_READY')
        deadline = time.monotonic()+3
        while not self.snap(10,1)[0]:
            if time.monotonic() > deadline:
                raise TimeoutError('workload did not become active')
            time.sleep(.001)

    def end(self):
        self.child.expect(r'__SEC_RC__(\d+)',timeout=15)
        data = self.child.before
        rc = int(self.child.match[1])
        self.child.expect('# ')
        if rc:
            raise RuntimeError(data[-500:])
        return json.loads(re.search(STATUS,data)[1])


def capture(model, path, group, fun, *args):
    path.mkdir(parents=True)
    r = dict(group=group, started=time.time(), raw=[])
    try:
        m = profile(model,group)
        if fun is calibrate and args:
            m['images']['qemu']=json.loads((ROOT/'build/irq-security/security-hardened/manifest.json').read_text())['images']['qemu']
            if sha(ROOT/m['images']['qemu']['path'])!=m['images']['qemu']['sha256']:
                raise ValueError('invalid calibration binary')
            args=()
        r['model'] = m
        g = Lab(m,path)
        try:
            g.boot()
            r['initial'] = g.status()
            r['snapshot'] = g.snap()
            if r['snapshot'][0] != 2:
                raise RuntimeError('snapshot version')
            fun(g,r,*args)
            r['final'] = g.status()
        finally:
            g.close()
    except Exception:
        r['error'] = traceback.format_exc()
    r['ended'] = time.time()
    put(path/'raw.json',r)
    print(path, 'ERROR' if 'error' in r else 'collected',flush=True)


def business(g,r,batch,label,storage):
    ids = list(STORE if storage else BENCH)
    random.Random(4520+batch).shuffle(ids)
    for case in ids:
        row = dict(case=case, pulses=[])
        r['raw'].append(row)
        row['before'] = g.status()
        g.child.sendline(f'xtest -t benchmark {case}; echo __SEC_RC__$?')
        g.child.expect(r'\* benchmark_'+str(case)+r' ([^\r\n]+)',timeout=15)
        row['title'] = g.child.match[1]
        start = time.monotonic()
        deadline = start + (300 if storage else 90)
        # A fixed, bounded series after the benchmark banner. No guest RPC
        # during measurement. Both control arms use the same terminal drain.
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError(case)
            if g.child.expect([r'__SEC_RC__(\d+)',pexpect.TIMEOUT],timeout=.1)==0:
                break
            if label=='B2' and len(row['pulses']) < 20:
                g.seq += 1
                g.inject(45,g.seq)
                row['pulses'].append([g.seq,time.monotonic()-start])
        row['seconds'] = time.monotonic()-start
        row['rc'] = int(g.child.match[1])
        g.child.expect('# ')
        row['after'] = g.status()
        put(g.out/'checkpoint.json',r)


def next_return(f):
    deadline = time.monotonic()+3
    while time.monotonic() < deadline:
        line = f.readline()
        if line.startswith('PV2 '):
            return dict(zip(FIELDS,map(int,line.split()[1:]),strict=True))
        if not line:
            time.sleep(.0002)
    raise TimeoutError('No matching trap return, inspect PLIC and serial logs')


def event(g,r,log,world,irq,index,seq=None):
    if irq==45 and seq is None:
        g.seq += 1
        seq = g.seq
    x = dict(index=index,world=world,source=irq,sequence=seq)
    r['raw'].append(x)
    g.inject(irq,seq if seq is not None else 1)
    x.update(next_return(log))
    if irq==45:
        x['t3'],x['t4'],x['last'],x['handled'] = g.snap(1,4)
    elif world:
        x['dropped'] = g.snap(5,1)[0]


def routing(g,r,n,latency=False,long_run=False):
    r.update(n=n, latency=latency, long_run=long_run,checks=[])
    with (g.out/'qemu.log').open() as log:
        for world in ([0] if long_run else [0,1]):
            if world:
                g.begin()
            for irq in ([45] if latency or long_run else [45,44]):
                for i in range(n):
                    event(g,r,log,world,irq,i)
                    if irq==44 and not world:
                        g.child.expect(r'\[ree-plic\] eoi cpu=0 hwirq=44',timeout=4)
                    if long_run and (i+1)%100==0:
                        state=g.status()
                        r['checks'].append(state)
                        with (g.out/'snapshots.jsonl').open('a') as f:
                            print(json.dumps(state),file=f)
                        if state['events']!=i+1 or state['memory_errors']:
                            raise RuntimeError('stability checkpoint mismatch')
            if world:
                r['workload']=g.end()
        r['post']=g.snap()


def sequences(g,r):
    with (g.out/'qemu.log').open() as log:
        for i,seq in enumerate([1,1,3,65536,0,2,3,4,65535,5,6,7,8]):
            event(g,r,log,0,45,i,seq)
            r['raw'][-1].update(state=g.status(),last_word=g.readl(0x30003008))


def integrity(g,r,batch):
    rates = [0,10,50,100]
    random.Random(4520+batch).shuffle(rates)
    with (g.out/'qemu.log').open() as log:
        for rate in rates:
            trial = dict(rate=rate,before=g.snap(),events=[])
            r['raw'].append(trial)
            g.begin()
            start=time.monotonic()
            for j in range(rate):
                time.sleep(max(0,start+j/rate-time.monotonic()))
                at=time.monotonic()-start
                g.inject(44)
                trial['events'].append(dict(at=at,**next_return(log)))
            trial['status']=g.end()
            trial['after']=g.snap()


def multisource(g,r):
    # Only normal, eligible sources. Test the existing device contract with
    # the hart stopped so firmware cannot race the host observation.
    base=0x3c000000
    claim=base+0x200004
    regs=[base+x for x in (0x10004,0x2004,0x11000,0x200000,43*4,45*4)]
    def snap(name,got=None):
        r['raw'].append(dict(step=name,claim=got,track=g.readl(base+0x12000),
            other=g.readl(base+0x12004),pending=g.readl(base+0x1004)))
    g.set_running(False)
    saved=[g.readl(a) for a in regs]
    r['saved']=saved
    try:
        snap('idle')
        for a,v in zip(regs,[saved[0]|0x2800,saved[1]|0x2800,0,0,2,3]):
            g.writel(a,v)
        r['eligible']=[g.readl(a) for a in regs]
        g.inject(45)
        snap('claim45',g.readl(claim))
        g.writel(0x30001000,3)
        snap('pending43')
        snap('busy',g.readl(claim))
        g.writel(claim,45)
        snap('release45')
        snap('claim43',g.readl(claim))
        g.writel(claim,43)
        snap('release43')
    finally:
        for a,v in zip(regs,saved):
            g.writel(a,v)
        r['restored']=[g.readl(a) for a in regs]
        g.set_running(True)


def sizes(g,r,batch,label):
    cases=[(a,b) for a in ('SHA256','AES-CBC') for b in (64,256,1024,4096)]
    random.Random(4520+batch).shuffle(cases)
    for alg,size in cases:
        opts = '--hash-perf -a SHA256' if alg=='SHA256' else '--aes-perf -c AES -m CBC -k 128'
        cmd=f'xtest {opts} -s {size} -w 0 -l 1 -v'
        g.command(cmd+' -n 20')
        row=dict(algorithm=alg,size=size,cmd=cmd+' -n 200',before=g.status(),pulses=[])
        r['raw'].append(row)
        g.child.sendline(row['cmd']+'; echo __SEC_RC__$?')
        g.child.expect(r'Starting test:[^\r\n]+')
        row['banner']=g.child.match[0]
        mark=time.monotonic()
        while g.child.expect([r'__SEC_RC__(\d+)',pexpect.TIMEOUT],timeout=.02):
            if time.monotonic()-mark>30:
                raise TimeoutError(cmd)
            if label=='B2' and len(row['pulses'])<3:
                g.seq+=1
                g.inject(45,g.seq)
                row['pulses'].append([g.seq,time.monotonic()-mark])
        row['output']=g.child.before
        row['rc']=int(g.child.match[1])
        g.child.expect('# ')
        row['after']=g.status()


def calibrate(g,r):
    def tick():
        return int(g.qtest('readq 0x3800bff8').split()[1],16)
    for i in range(220):
        a=tick()
        b=tick()
        g.inject(45,i+1)
        until=time.monotonic()+2
        while g.snap(4,1)[0]!=i+1:
            if time.monotonic()>until:
                raise TimeoutError(i)
        c=tick()
        r['raw'].append([a,b,c])
