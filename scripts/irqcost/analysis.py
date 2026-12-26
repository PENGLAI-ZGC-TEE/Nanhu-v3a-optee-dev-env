"""Offline replay. No conclusions are emitted for partially captured runs."""
import csv
import json
import re
from pathlib import Path
from statistics import median,mean
import numpy as np
from e9.check import check_rows,check_qtest,transactions,require
from paper_v2.collect import STATUS,FIELDS,ROOT,sha
from paper_v2.checks import route
from . import zero,routes

BASE=ROOT/'build/irqcost'
DEST=BASE/'report'


def read(p):
    return json.loads(p.read_text())


def write(name,records):
    with (DEST/(name+'.csv')).open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)


def verify_plan(base):
    m=read(base/'plan.json')
    for fn,digest in m['hashes'].items():
        require(sha(ROOT/fn)==digest,fn)
    for model in m['models'].values():
        for f in model['images'].values():
            require(sha(ROOT/f['path'])==f['sha256'],f['path'])
    require(m['pins']==zero.PINS,'pins')
    return m


def data(path):
    r=read(path/'raw.json')
    require(r['affinity']==r['last']==dict(zip(('io','vcpu','driver'),[[x] for x in zero.PINS])),path)
    log=(path/'qemu.log').read_text()
    serial=(path/'serial.log').read_text()
    require('Kernel panic' not in serial and 'hwirq=45' not in serial,'serial')
    return r,log,serial,transactions((path/'qtest.log').read_text())


def clean(s):
    require(not any(s[k] for k in ('unexpected_events','memory_errors','workload_errors')),'trusted error')


def zero_rows():
    base=BASE/'zero01'
    m=verify_plan(base)
    require(m['order']==[list(t) for t in zero.design()] and m['slots']==zero.SLOTS,'order')
    prev=0
    rows=[]
    for i,(first,alg) in enumerate(m['order']):
        for g in sorted(m['models'],key=lambda x:x!=first):
            r,log,serial,tx=data(base/f'{i:02}-{g}')
            require(prev<=r['start']<r['end'] and 'PV2 ' not in log,'zero overlap or extra event')
            prev=r['end']
            states=[json.loads(s) for s in re.findall(STATUS,serial)]
            require(states==[v for t in r['trials'] for v in [t['before'],t['after']]],'states')
            for s in states:
                clean(s)
                require(s['events']==s['ns_interrupts']==0 and s['digest']==states[0]['digest'],'injection')
            expected=[(a,j) for a in sorted(zero.COMMANDS,key=lambda x:x!=alg) for j in range(3)]
            parts=serial.split('Starting test: ')[1:]
            for (a,j),t,part in zip(expected,r['trials'],parts,strict=True):
                n=200 if j else 20
                require((a,n,0,0)==(t['algorithm'],t['n'],t['dose'],t['rc']),'trial')
                require(part.startswith('SHA256,' if a=='SHA256' else 'CBC, encrypt, keysize=128')
                        and 'size=1024 bytes' in part and f'inner loops=1, loops={n}, warm-up=0' in part
                        and '__SEC_RC__0' in part,'xtest config')
                require([s[0] for s in t['slots']]==(zero.SLOTS if j else []) and
                        all(s[2]==0 for s in t['slots']),'slots')
                check_qtest(tx,m['models'][g]['trace'],t)
                check_rows(t['rows'],a,n)
                us,=re.findall(r'mean=([\d.]+)us stddev=',part)
                if j:
                    cmd=mean((v[3]-v[0])/10 for v in t['rows'][1:])
                    sys=mean((v[2]-v[1])/10 for v in t['rows'][1:])
                    rows.append(dict(block=i,first=first,group=g,algorithm=a,rep=j,xtest=float(us),
                                     command=cmd,syscall=sys,outside=float(us)-cmd))
            require(next(tx,None) is None,'qtest residue')
    return rows


def cost_fields(c,e):
    irq,t1,t6,u,s,res,m=c
    require((irq,t1,t6)==(e['irq'],e['t1'],e['t6']) and res==0 and
            min(u,s,m)>=0 and s>0 and (e['ctx'] or m>0),'counter match')
    return dict(user=u,supervisor=s,machine=m,total=u+s+m)


def paths(counting,isolated=False):
    base=BASE/'isolated01' if isolated else BASE/('count01' if counting else 'time01')
    p=verify_plan(base)
    order=routes.schedule(8)
    expected_order=[irq for _,irq in order] if isolated else [list(t) for t in order]
    require(p.get('counting',False)==counting and p['n']==100 and p['warmup']==10 and
            p['order']==expected_order,'path plan')
    rows=[]
    prev=0
    for i,(first,irq0) in enumerate(order):
        if isolated:
            runs=[('hardened',irq,str(irq)) for irq in (irq0,89-irq0)]
        else:
            runs=[(g,irq0,g) for g in sorted(p['models'],key=lambda x:x!=first)
                  if not counting or g=='hardened']
        for g,irq0,label in runs:
            r,log,serial,tx=data(base/f'{i:02}-{label}')
            require(prev<=r['start']<r['end'] and r['console'].split()[0]=='1','timing')
            prev=r['end']
            hard=g=='hardened'
            calls=re.findall(r'plic-tee (claim|complete): ctx=(\d) hart=0 mode=. irq=(4[45]) sec=(\d) ws=(\d)',log)
            pv=[dict(zip(FIELDS,map(int,line.split()),strict=True)) for line in re.findall('^PV2 (.+)$',log,re.M)]
            costs=[list(map(int,line.split())) for line in re.findall('^COST (.+)$',log,re.M)]
            require(len(costs)==(len(pv) if counting else 0),'counter coverage')
            if isolated:
                tx=list(tx)
                addr=p['models'][g]['snapshot']+8
                require(len(tx)==220 and all(req==['read',hex(addr),'32'] for req,_ in tx[1::2]),'reads')
            writes=[req for req,_ in tx if req[0]=='writel']
            expected=[(w,irq,j) for w in range(1+int(hard)) for irq in ([irq0,89-irq0] if hard else [44])
                       for j in range(110)]
            if isolated:
                expected=[(0,irq0,j) for j in range(110)]
            seq=0
            for k,((w,irq,j),e,v,cmd) in enumerate(zip(expected,r['raw'],pv,writes,strict=True)):
                route(e,w,irq)
                require(e['index']==j and all(e[key]==v[key] for key in v),'PV2 agreement')
                if irq==45:
                    seq+=1
                    require(e['handled']==e['sequence']==seq,'handler')
                if w:
                    s=r['workload']
                    require(s['workload_start_tick']<=e['t0']<=e['t6']<=s['workload_end_tick'],'TEE window')
                    if irq==44:
                        require(e['dropped']==j+1,'drop count')
                require(cmd==['writel',hex(0x30003000 if irq==45 else 0x30002000),hex(seq*2+1 if irq==45 else 3)],'pulse')
                require(calls[2*k:2*k+2]==[(op,str(e['ctx']),str(irq),str(e['sec']),str(w))
                        for op in ('claim','complete')],'PLIC')
                fields=cost_fields(costs[k],e) if counting else dict(
                    wait_us=(e['t1']-e['t0'])/10,service_us=(e['t6']-e['t1'])/10,total=(e['t6']-e['t0'])/10)
                rows.append(dict(block=i,group=g,origin='TEE' if w else 'REE',irq=irq,
                                 index=j,warmup=int(j<10),**fields))
            clean(r['status'])
            require(len(calls)==2*len(pv) and r['status']['events']==seq and
                    r['status']['ns_interrupts']==110*hard*(not isolated),'event totals')
    return rows
