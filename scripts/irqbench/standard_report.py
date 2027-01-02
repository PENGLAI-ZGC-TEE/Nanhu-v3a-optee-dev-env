"""Replay E7.3-D from the serial, QTest and QEMU logs and summarize per boot."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
from statistics import mean
import struct

from e9.check import require, transactions
from irqcost.report import paired
from paper_v2.collect import FIELDS, STATUS
from . import standard as s


def read(path):
    return json.loads(path.read_text())


def table(path, rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def replay_slots(tx, trace, t, seq):
    def counter():
        cmd,reply=next(tx)
        require(cmd==['readq',hex(trace)],cmd)
        return int(reply[0],16)

    def boundary(index, col):
        cmd,reply=next(tx)
        require(cmd==['read',hex(trace+56*(1+index%512)),'56'],cmd)
        return struct.unpack('<7Q', bytes.fromhex(reply[0][2:]))[col]

    start=counter()
    require(start==t['first'],'starting counter')
    pulses=s.active(t['dose'])
    previous=0
    for i,(target,slot) in enumerate(zip(s.TARGETS,t['slots'],strict=True)):
        done=counter()-start-1
        while done<target:
            done=counter()-start-1
        require(previous<=done<s.N and done==slot[0],'counter or window')
        previous=done
        if not i:
            require(done<512 and boundary(start+1,0)==t['begin'],'first measured command')
        req,_=next(tx)
        if i in pulses:
            seq+=1
            require(req==['writel','0x30003000',hex(2*seq+1)] and slot[1]==seq,'injection')
        else:
            require(req==['readl','0x30003004'] and not slot[1],'sham read')
    require(counter()==t['last']==start+1+s.N,'5000 calls plus setup')
    require(boundary(t['last']-1,3)==t['finish']>t['begin'],'last measured command')
    return seq


def check_event(e,t,prev):
    require((e['irq'],e['sec'],e['ctx'],e['ws']) in ((45,1,0,0),(45,1,1,1)), 'route')
    require(e['gpr']==0 and all(e[k]==1 for k in ('pc','privilege','satp','sie')), 'return')
    require(t['begin']<=e['t0']<=e['t1']<=e['t2']<=e['t5']<=e['t6']<=t['finish']
            and e['t0']>=prev, 'outside batch or overlapping IRQ')


def replay(path,i,model,*,expected=None):
    planned=list(s.schedule(i) if expected is None else expected)
    raw=read(path/'raw.json')
    require('error' not in raw and raw['block']==i and raw['model']==model,'boot identity')
    cmd=read(path/'command.json')
    require(cmd[0]==str(s.ROOT/model['images']['qemu']['path']) and
            cmd[cmd.index('-bios')+1]==str(s.ROOT/model['images']['firmware']['path']), 'images')
    pins=dict(zip(('io','vcpu','driver'),[[x] for x in s.PINS[i]]))
    require(raw['pins']==raw['pins_end']==pins,'affinity')
    serial=(path/'serial.log').read_text()
    require('Kernel panic' not in serial and 'hwirq=45' not in serial,'panic or Linux claim')
    states=[json.loads(m) for m in re.findall(STATUS,serial)]
    rows=raw['trials']
    require(states==[r[k] for r in rows for k in ('before','after')],'trusted states')
    parts=re.split(STATUS,serial)
    require(all(not any(v[k] for k in ('unexpected_events','memory_errors','workload_errors'))
                and v['digest']==states[0]['digest'] for v in states),'trusted integrity')
    log=(path/'qemu.log').read_text()
    pv=[dict(zip(FIELDS,map(int,line.split()),strict=True)) for line in re.findall('^PV2 (.+)$',log,re.M)]
    ops=re.findall(r'plic-tee (claim|complete): ctx=(\d) hart=0 mode=. irq=(4[45]) sec=(\d) ws=(\d)',log)
    require(ops==[(op,str(e['ctx']),'45','1',str(e['ws'])) for e in pv
                  for op in ('claim','complete')],'claim/complete')
    tx=transactions((path/'qtest.log').read_text())
    seq=prev=0
    trials=[]
    for j,(t,(case,dose)) in enumerate(zip(rows,planned,strict=True)):
        require((t['case'],t['dose'],t['cmd'])==(case,dose,'xtest '+s.CASES[case]),'schedule')
        output=parts[4*j+2]
        require(s.measured(case,output)==t['us'] and output.count('__SEC_RC__0')==2,'serial result')
        end=replay_slots(tx,model['trace'],t,seq)
        require(seq==t['before']['events']==t['before']['last_sequence'] and
                end==seq+dose==t['after']['events']==t['after']['last_sequence'],'event count')
        events=pv[seq:end]
        require(len(events)==dose,'return count')
        for event in events:
            check_event(event,t,prev)
            prev=event['t6']
        trials.append(dict(boot=i,case=case,dose=dose,position=j,us=t['us'],
                           ree=sum(e['ws']==0 for e in events),tee=sum(e['ws']==1 for e in events),
                           first=t['begin'],last=t['finish']))
        seq=end
    require(next(tx,None) is None and len(pv)==seq==sum(d for _,d in planned),'log coverage')
    return trials


def summarize(trials):
    samples=defaultdict(list)
    for t in trials:
        samples[t['case'],t['boot'],t['dose']].append(t['us'])
    rows=[]
    blocks=[]
    for case in s.CASES:
        for dose in s.DOSES:
            x,y=[],[]
            for i in range(12):
                zero=samples[case,i,0]
                obs=samples[case,i,dose]
                require(len(zero)==len(obs)==2,'mirrored samples')
                a,b=(mean(zero),mean(obs)) if dose else tuple(zero)
                x.append(a)
                y.append(b)
                blocks.append(dict(case=case,dose=dose,boot=i,base=a,test=b,pct=100*(b-a)/a))
            rows.append(dict(case=case,dose=dose,**paired(x,y)))
    return rows,blocks


def report(out):
    meta=read(out/'plan.json')
    require(meta['cases']==s.CASES and meta['targets']==list(s.TARGETS)
            and meta['driver']==s.sha(Path(s.__file__)) and
            meta['model']==s.profile(s.MODEL,'hardened'),'plan mismatch')
    trials=[]
    for i in range(12):
        trials.extend(replay(out/f'{i:02}',i,meta['model']))
        print(i,'PASS',flush=True)
    stats,blocks=summarize(trials)
    table(out/'trials.csv',trials)
    table(out/'blocks.csv',blocks)
    table(out/'summary.csv',stats)
    print(len(trials),'batches',sum(r['ree'] for r in trials),'REE',sum(r['tee'] for r in trials),'TEE')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    report(parser.parse_args().out)
