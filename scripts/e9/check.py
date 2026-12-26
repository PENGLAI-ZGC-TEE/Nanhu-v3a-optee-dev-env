"""Replay host, PLIC and OP-TEE evidence without booting the guest."""
import json
import re
import struct
from collections import Counter
from pathlib import Path

from paper_v2.build import ROOT, sha
from paper_v2.collect import FIELDS, STATUS
from .collect import plan, SEED, SLOTS, DOSES


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def window(rows, tick):
    """Return command index and measured region. Use half-open intervals."""
    for i,(start,enter,leave,end,*_) in enumerate(rows):
        if start <= tick < end:
            return i, 'syscall' if enter <= tick < leave else 'command'
    return -1, 'between'


def check_rows(rows, algorithm, n):
    require(len(rows)==n+1 and rows[0][4:]==[0,0,0], 'missing setup or wrong count')
    last=rows[0][3]
    for start,enter,leave,end,kind,size,calls in rows[1:]:
        require(last<=start<=enter<leave<=end, 'nonmonotonic guest time')
        require([kind,size,calls]==[1 if algorithm=='SHA256' else 2,1024,1],
                'unexpected crypto syscall, length or count')
        last=end


def transactions(log):
    # qtest records each command followed by its response.
    req=None
    for line in log.splitlines():
        if line.startswith('[R '):
            require(req is None,'unanswered qtest')
            req=line.split('] ',1)[1].split()
        elif line.startswith('[S '):
            value=line.split('] ',1)[1].split()
            require(req and value[0]=='OK','bad qtest response')
            yield req,value[1:]
            req=None
    require(req is None,'incomplete qtest')


def check_qtest(tx,trace,t):
    def counter():
        req,reply=next(tx)
        require(req==['readq',hex(trace)],'wrong trace symbol')
        return int(reply[0],16)
    first=counter()
    require(first==t['first'],'first counter')
    for target,observed,seq in t['slots']:
        done=counter()-first
        while done<target:
            done=counter()-first
        req,_=next(tx)
        require(done==observed and done<201, 'slot outside test')
        if seq:
            require(req==['writel','0x30003000',hex(seq*2+1)],'pulse value')
        else:
            require(req==['readl','0x30003004'],'control transaction')
    last=counter()
    require(last==t['last'] and last-first==t['n']+1,'committed count')
    addr=first
    actual=[]
    while addr<last:
        req,reply=next(tx)
        require(req[:2]==['read',hex(trace+(addr%512+1)*56)],'ring address')
        block=bytes.fromhex(reply[0][2:])
        require(len(block)==int(req[2]) and 0<len(block)<=56*(512-addr%512),'ring length')
        actual.extend(list(v) for v in struct.iter_unpack('<7Q',block))
        addr+=len(block)//56
    require(actual==t['rows'],'trace differs from qtest log')


def event_rows(events,rows,first_seq):
    out=[]
    for i,p in enumerate(events):
        require((p['irq'],p['sec'],p['ctx'],p['ws']) in [(45,1,0,0),(45,1,1,1)],
                'wrong claim context')
        require(p['gpr']==0 and all(p[k]==1 for k in ('pc','privilege','satp','sie')),
                'context mismatch')
        stamps=[p[k] for k in ('t0','t1','t2','t5','t6')]
        require(rows[0][0]<=stamps[0]<=stamps[-1]<=rows[-1][3] and
                stamps==sorted(stamps),'outside measurement envelope')
        x=dict(sequence=first_seq+i,**p)
        for key in ['t0','t1','t2','t6']:
            index,region=window(rows,p[key])
            x[key+'_index']=index
            x[key+'_region']=region
        x['same_syscall']=int(x['t1_region']=='syscall' and x['t6_region']=='syscall'
                             and x['t1_index']==x['t6_index'])
        x['arrival_to_trap_us']=(p['t1']-p['t0'])/10
        x['total_us']=(p['t6']-p['t0'])/10
        out.append(x)
    return out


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
        dose={'three':3,'twelve':12}.get(arm,0)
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


def load(out):
    meta=json.loads((out/'plan.json').read_text())
    require(meta['seed']==SEED and meta['slots']==SLOTS and len(meta['order'])==24,'plan')
    for name,digest in meta['hashes'].items():
        require(sha(ROOT/name)==digest,'input changed '+name)
    for m in meta['models'].values():
        for v in m['images'].values():
            require(sha(ROOT/v['path'])==v['sha256'],'image changed')
    accum=[[],[],[]]
    finished=0
    for i,groups in enumerate(meta['order']):
        require(sorted(groups)==['baseline','hardened'],'unpaired profiles')
        for g in groups:
            path=out/f'{i:02}-{g}'
            try:
                trials,pulses,ops,start,end=replay(path,meta)
            except Exception as exc:
                raise ValueError(f'{path}: {exc}') from exc
            require(finished<=start<end,'overlapping VMs')
            finished=end
            for array,part in zip(accum,[trials,pulses,ops]):
                array.extend(part)
    return accum


def secure_replay(out,cpus):
    """Only the explicit PTA workload enables native IRQs around provider calls."""
    from .secure import TARGETS
    import hashlib
    meta=json.loads((out/'plan.json').read_text())
    m=meta['model']
    require(meta['cpus']==cpus and meta['reference']==hashlib.sha256(bytes(1024)).hexdigest(),
            'PTA plan')
    for fn,digest in meta['inputs'].items():
        require(sha(ROOT/fn)==digest,'changed PTA source '+fn)
    for x in m['images'].values():
        require(sha(ROOT/x['path'])==x['sha256'],'PTA image mismatch')
    require(len(meta['order'])==12 and set(Counter(map(tuple,meta['order'])).values())=={2},
            'PTA order balance')
    data=[]
    pulses=[]
    last_end=0
    for i,doses in enumerate(meta['order']):
        path=out/f'{i:02}'
        r=json.loads((path/'raw.json').read_text())
        require(sorted(doses)==[0,3,12] and 'error' not in r and
                last_end<=r['started']<r['ended'],'PTA sessions')
        last_end=r['ended']
        require(r['affinity']==r['affinity_end']==dict(zip(('io','vcpu','driver'),
                [[v] for v in cpus])),'PTA affinity')
        log=(path/'qemu.log').read_text()
        pv=[dict(zip(FIELDS,map(int,line.split()),strict=True)) for line in
            re.findall('^PV2 (.+)$',log,re.M)]
        require(len(pv)==15 and all(v['ctx']==v['ws']==1 for v in pv),'not direct TEE IRQ')
        require(re.findall(r'plic-tee (claim|complete): ctx=1 hart=0 mode=S irq=45 sec=1 ws=1',
                           log)==['claim','complete']*15,'PTA PLIC events')
        states=[json.loads(x) for x in re.findall(STATUS,(path/'serial.log').read_text())]
        require(states==[r['initial']]+[x['status'] for x in r['trials']],'PTA status')
        tx=list(transactions((path/'qtest.log').read_text()))
        slots=[req for req,_ in tx if req[0] in ('readl','writel')]
        windows=[(int(req[1],16),raw[0]) for req,raw in tx if req[0]=='read' and req[2]=='2048']
        require(len(slots)==36 and len(windows)==48,'PTA log coverage')
        seq=0
        for j,(dose,t) in enumerate(zip(doses,r['trials'],strict=True)):
            require(t['dose']==dose and len(t['windows'])==2048,'PTA count')
            state=t['status']
            require(state['workloads']==j+1 and state['events']==state['last_sequence']==seq+dose
                    and state['digest']==states[0]['digest'] and not any(state[k] for k in
                    ['unexpected_events','workload_errors','memory_errors']),'SHA reference or delivery')
            expected=[]
            for k,(target,done,value) in enumerate(t['slots']):
                require(target==TARGETS[k] and target<=done<2048 and bool(value)==(k in DOSES[dose]),
                        'PTA scheduling')
                if value:
                    seq+=1
                    require(value==seq,'PTA sequence')
                    expected.append(['writel','0x30003000',hex(2*seq+1)])
                else:
                    expected.append(['readl','0x30003004'])
            require(expected==slots[j*12:j*12+12],'PTA slot MMIO')
            actual=[]
            for b,(address,hexdata) in enumerate(windows[j*16:j*16+16]):
                require(address==m['trace']+16+b*2048,'PTA read address')
                actual.extend([*pair] for pair in struct.iter_unpack('<QQ',bytes.fromhex(hexdata[2:])))
            require(actual==t['windows'],'PTA raw time windows')
            end=state['workload_start_tick']
            for a,b in actual:
                require(end<=a<b,'PTA time order')
                end=b
            require(end<=state['workload_end_tick'],'PTA workload end')
            events=event_rows(pv[seq-dose:seq],[[a,a,b,b] for a,b in actual],seq-dose+1)
            for e in events:
                e['same_provider']=e.pop('same_syscall')
                for k in ('t0','t1','t2','t6'):
                    if e[k+'_region']=='syscall':
                        e[k+'_region']='provider'
                pulses.append(dict(block=i,dose=dose,**e))
            data.append(dict(block=i,dose=dose,
                 workload_us=(state['workload_end_tick']-state['workload_start_tick'])/20480,
                 provider_us=sum(b-a for a,b in actual)/20480,
                 confirmed=sum(x['same_provider'] for x in events)))
    return data,pulses
