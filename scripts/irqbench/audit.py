"""Offline cross-checks of the archived measurements."""
import json
import re
import struct
from e9.check import (require, transactions, check_rows, check_qtest, event_rows,
                      FIELDS, STATUS, ROOT, sha)
from .load import plan, NAMES, SLOTS, DOSES, OUT

def replay(path,meta):
    r=json.loads((path/'raw.json').read_text())
    require('error' not in r,r.get('error','boot error'))
    group=r['group']
    index=r['index']
    require(path.name==f'{index:02}-{group}' and r['model']==meta['models'][group],'profile')
    expected=dict(zip(('io','vcpu','driver'),[[v] for v in meta['cpus']]))
    require(r['affinity']==r['affinity_end']==expected,'CPU affinity')
    serial=(path/'serial.log').read_text()
    log=(path/'qemu.log').read_text()
    require('Kernel panic' not in serial and 'hwirq=45' not in serial,'panic or Linux claim')
    pv=[dict(zip(FIELDS,map(int,s.split()),strict=True)) for s in
        re.findall('^PV2 (.+)$',log,re.M)]
    calls=re.findall(r'plic-tee (claim|complete): ctx=(\d) hart=0 mode=. irq=45 sec=1 ws=(\d)',log)
    require(calls==[(op,str(x['ctx']),str(x['ws'])) for x in pv for op in ('claim','complete')],
            'missing PLIC record')
    states=[json.loads(s) for s in re.findall(STATUS,serial)]
    require(states==[s for t in r['trials'] for s in [t['before'],t['after']]],'serial status')
    require(all(not any(s[k] for k in ['unexpected_events','memory_errors','workload_errors'])
                and s['digest']==states[0]['digest'] for s in states),'trusted state')
    parts=serial.split('Starting test: ')[1:]
    tx=transactions((path/'qtest.log').read_text())
    seq=0
    trials=[]
    pulses=[]
    operations=[]
    expected=[(alg,a) for alg,arms in plan(index,group) for a in ('warmup',*arms)]
    for t,(alg,arm),part in zip(r['trials'],expected,parts,strict=True):
        n=20 if arm=='warmup' else 200
        dose=NAMES.get(arm,0)
        require((t['algorithm'],t['arm'],t['dose'],t['n'],t['rc'])==(alg,arm,dose,n,0),
                'condition mismatch')
        require(part.startswith('SHA256,' if alg=='SHA256' else 'CBC, encrypt, keysize=128')
                and 'size=1024 bytes' in part and f'inner loops=1, loops={n}, warm-up=0' in part
                and '__SEC_RC__0' in part,'xtest configuration')
        perf=re.findall(r'mean=([\d.]+)us stddev=([\d.]+)us .*?\(([\d.]+)MiB/s\)',part)
        require(len(perf)==1 and perf[0][0]+'us stddev=' in t['output'],'xtest summary')
        require(t['before']['events']==seq and t['after']['events']==seq+dose and
                t['after']['last_sequence']==seq+dose,'event count')
        require([s[0] for s in t['slots']]==(SLOTS if n==200 else []),'slot coverage')
        require(tuple(i for i,s in enumerate(t['slots']) if s[2])==DOSES[dose] and
                [s[2] for s in t['slots'] if s[2]]==list(range(seq+1,seq+dose+1)), 'pulse schedule')
        check_qtest(tx,r['model']['trace'],t)
        check_rows(t['rows'],alg,n)
        if n==20:
            continue
        rows=t['rows'][1:]
        base=dict(block=index,algorithm=alg,arm=arm)
        new=event_rows(pv[seq:seq+dose],rows,seq+1)
        pulses.extend(dict(**base,**p) for p in new)
        seq+=dose
        for j,(a,b,c,d,*_) in enumerate(rows):
            operations.append(dict(**base,iteration=j,command_start=a,syscall_start=b,
                                   syscall_end=c,command_end=d,command_us=(d-a)/10,
                                   syscall_us=(c-b)/10))
        mean,sd,mib=map(float,perf[0])
        trials.append(dict(**base,xtest_us=mean,xtest_sd_us=sd,mib_s=mib,
                 command_us=sum(x[3]-x[0] for x in rows)/(10*n),
                 syscall_us=sum(x[2]-x[1] for x in rows)/(10*n),
                 envelope_us=(rows[-1][3]-rows[0][0])/(10*n),pulses=dose))
    require(next(tx,None) is None and seq==len(pv),'unattributed transaction')
    return trials,pulses,operations,r['started'],r['ended']


from . import integrity as it
from .load import CPUS
from bisect import bisect_right


def read_plan(path):
    meta=json.loads((path/'plan.json').read_text())
    require(meta['cpus']==CPUS,'cpu plan')
    for name,digest in meta['hashes'].items():
        require(sha(ROOT/name)==digest,name)
    m=meta['model'] if 'model' in meta else meta['models']['hardened']
    for x in m['images'].values():
        require(sha(ROOT/x['path'])==x['sha256'],'image mismatch')
    return meta


def check_event(p,irq):
    require([p[k] for k in ('irq','sec','ctx','ws')]==[irq,int(irq==45),1,1],'PTA route')
    require([p[k] for k in ('gpr','pc','privilege','satp','sie')]==[0,1,1,1,1],'PTA context')
    ticks=[p[k] for k in ('t0','t1','t2','t5','t6')]
    require(ticks==sorted(ticks),'PTA event time')


def same_call(windows,starts,p):
    j=bisect_right(starts,p['t1'])-1
    return int(j>=0 and p['t6']<windows[j][1])


def secure(path,i,meta):
    raw=json.loads((path/'raw.json').read_text())
    require('error' not in raw,raw.get('error'))
    require(raw['affinity']==raw['affinity_end']==dict(zip(('io','vcpu','driver'),
            [[v] for v in CPUS])),'pins')
    serial=(path/'serial.log').read_text()
    require('Kernel panic' not in serial and 'hwirq=45' not in serial,'Linux claim or panic')
    states=[json.loads(s) for s in re.findall(STATUS,serial)]
    require(states==[raw['initial']]+[t['status'] for t in raw['trials']],'PTA serial')
    log=(path/'qemu.log').read_text()
    pv=[dict(zip(FIELDS,map(int,line.split()),strict=True)) for line in
        re.findall('^PV2 (.+)$',log,re.M)]
    ops=re.findall(r'plic-tee (claim|complete): ctx=(\d) hart=0 mode=. irq=(4[45]) sec=(\d) ws=(\d)',log)
    require(ops==[(op,'1',str(e['irq']),str(e['sec']),'1') for e in pv
                  for op in ('claim','complete')],'PTA claim/complete')
    tx=list(transactions((path/'qtest.log').read_text()))
    slots=[req for req,_ in tx if req[0] in ('readl','writel')]
    blocks=[(int(req[1],16),reply[0]) for req,reply in tx if req[0]=='read' and req[2]=='2048']
    require(len(slots)==96 and len(blocks)==128,'PTA log counts')
    trials=[]
    events=[]
    ns=seq=0
    for n,((alg,arm),t) in enumerate(zip(meta['order'][i],raw['trials'],strict=True)):
        require([t['algorithm'],t['arm'],t['count']]==[alg,arm,2048],'PTA config')
        w=[]
        for k,(addr,data) in enumerate(blocks[n*16:n*16+16]):
            require(addr==meta['model']['trace']+16+2048*k,'PTA trace addr')
            w.extend(list(x) for x in struct.iter_unpack('<QQ',bytes.fromhex(data[2:])))
        require(w==t['windows'] and len(w)==2048,'PTA windows')
        s=t['status']
        start=s['workload_start_tick']
        end=s['workload_end_tick']
        prev=start
        for a,b in w:
            require(prev<=a<b<=end,'PTA times')
            prev=b
        starts=[a for a,b in w]
        base=dict(block=i,algorithm=alg,arm=arm)
        overlaps={44:0,45:0}
        counts={44:0,45:0}
        for j,([target,count,irq],goal) in enumerate(zip(t['slots'],it.TARGETS,strict=True)):
            require(target==goal<=count<2048 and irq==it.source(arm,i,j),'slot target')
            cmd=['readl','0x30003004']
            if irq:
                p=pv[len(events)]
                check_event(p,irq)
                require(start<=p['t0']<=p['t6']<end,'outside workload')
                seq+=int(irq==45)
                ns+=int(irq==44)
                cmd=['writel',hex(0x30003000 if irq==45 else 0x30002000),
                     hex(2*seq+1 if irq==45 else 3)]
                inside=same_call(w,starts,p)
                counts[irq]+=1
                overlaps[irq]+=inside
                events.append(dict(**base,slot=j,**p,same_call=inside,total_us=(p['t6']-p['t0'])/10))
            require(slots[12*n+j]==cmd,'PTA source')
        require(s['workloads']==n+1 and s['events']==s['last_sequence']==seq and
                s['ns_interrupts']==ns and s['digest']==states[0]['digest'] and
                not any(s[k] for k in ['unexpected_events','workload_errors','memory_errors']),
                'PTA reference or counts')
        covered=all(not counts[q] or overlaps[q] for q in counts)
        trials.append(dict(**base,computations=len(w),irq44=counts[44],irq45=counts[45],
            inside44=overlaps[44],inside45=overlaps[45],elapsed_us=(end-start)/10,
            errors=s['workload_errors'],coverage='PASS' if covered else 'INCOMPLETE'))
    require(len(events)==len(pv)==72,'PTA unmatched')
    return trials,events
