"""Validate E7.3-D default-clock randomized block runs, including both boundaries of every IRQ."""
from itertools import combinations
import argparse
import json
import re
import struct
from pathlib import Path
from statistics import median
import numpy as np

from . import elapsed as c
from .standard_report import read, table, check_event, FIELDS, STATUS, transactions, require
from paper_v2.build import ROOT, sha


def check_slots(tx,trace,t,boot,seq):
    def counter():
        cmd,r=next(tx)
        require(cmd==['readq',hex(trace)],cmd)
        return int(r[0],16)

    def progress(target):
        done=counter()-start-1
        while done<target:
            done=counter()-start-1
        return done

    def stamp(pos):
        cmd,r=next(tx)
        require(cmd==['read',hex(trace+56*(1+pos%512)),'56'],cmd)
        return struct.unpack('<7Q',bytes.fromhex(r[0][2:]))[0]

    start=counter()
    require(start==t['first'],'first counter')
    previous=last=0
    for j,(w,label) in enumerate(zip(t['windows'],c.sequence(boot,t['case']),strict=True)):
        require(label==w['label'],'order mismatch')
        pulse=c.pulses(label)
        pos=c.FIRST+c.LENGTH*j
        idx=start+1+pos
        for k,(target,slot) in enumerate(zip(c.TARGETS,w['slots'],strict=True)):
            done=progress(pos+target)
            require(last<=done<pos+c.LENGTH and done==slot[0],'late slot')
            last=done
            req,_=next(tx)
            if k in pulse:
                seq+=1
                require(req==['writel','0x30003000',hex(2*seq+1)] and slot[1]==seq,'injection')
            else:
                require(req==['readl','0x30003004'] and slot[1]==0,'sham')
        last=progress(pos+c.LENGTH+2)
        require(last==w['at'] and last-pos<500,'ring validity')
        require(stamp(idx)==w['begin'] and (not j or previous==w['begin']),'window continuity')
        require(w['begin']<stamp(idx+c.LENGTH)==w['finish'],'clock')
        previous=w['finish']
    require(counter()==t['last']==start+1+c.N,'setup plus 5000 calls')
    return seq


def replay(path,i,model):
    raw=read(path/'raw.json')
    require('error' not in raw and raw['block']==i and raw['model']==model,'boot identity')
    cmd=read(path/'command.json')
    require(cmd[0]==str(ROOT/model['images']['qemu']['path']) and
            cmd[cmd.index('-bios')+1]==str(ROOT/model['images']['firmware']['path']), 'images')
    require(cmd[cmd.index('-smp')+1]=='1','hart count')
    require('-icount' not in cmd,'clock')
    for key in ('linux','tee','overlay'):
        require(any(x.startswith('loader,file='+str(ROOT/model['images'][key]['path'])+',') for x in cmd),key)
    pins=dict(zip(('io','vcpu','driver'),[[x] for x in c.PINS[i%len(c.PINS)]]))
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
    event_rows=[]
    for j,(t,case) in enumerate(zip(rows,c.order(tuple(c.CASES),i),strict=True)):
        dose=217
        require((t['case'],t['cmd'])==(case,'xtest '+c.CASES[case]),'schedule')
        output=parts[4*j+2]
        require(c.measured(case,output)==t['us'] and output.count('__SEC_RC__0')==2,'serial result')
        end=check_slots(tx,model['trace'],t,i,seq)
        require(seq==t['before']['events']==t['before']['last_sequence'] and
                end==seq+dose==t['after']['events']==t['after']['last_sequence'],'event count')
        events=pv[seq:end]
        require(len(events)==dose,'missing return')
        for pos,w in enumerate(t['windows']):
            count=len(c.pulses(w['label']))
            duration=w['finish']-w['begin']
            handler=sum(e['t6']-e['t1'] for e in pv[seq:seq+count])
            trials.append(dict(boot=i,case=case,cycle=pos//7,position=pos%7,label=w['label'],
                 ticks=duration,irq=count,handler=handler,share=100*handler/duration,
                 xtest_us=t['us'],sched_wait_ns=t['sched_delta'][1]))
            for _ in range(count):
                e=pv[seq]
                check_event(e,w,prev)
                require(e['t6']<w['finish'],'return at next boundary')
                event_rows.append(dict(boot=i,case=case,cycle=pos//7,dose=count,sequence=seq+1,**e,
                                       handler=e['t6']-e['t1'],waiting=e['t1']-e['t0']))
                prev=e['t6']
                seq+=1
    require(next(tx,None) is None and seq==len(pv)==1302,'log coverage')
    return trials,event_rows


def effect(windows):
    require(len(windows)==7 and {x['label'] for x in windows}==set(c.LABELS),'incomplete block')
    ticks={x['label']:x['ticks'] for x in windows}
    require(min(ticks.values())>0,'duration')
    base=(ticks['zero']+ticks['sham'])/2
    y={0:0,**{int(k):100*(v-base)/base for k,v in ticks.items() if k.isdigit()}}
    slopes=[(y[b]-y[a])/(b-a) for a,b in combinations(sorted(y),2)]
    return dict(slope=median(slopes),noise=100*(ticks['sham']/ticks['zero']-1),
                **{str(d):y[d] for d in sorted(y) if d})


def summarize(rows):
    cycles=[]
    boots=[]
    summary=[]
    idx=np.random.default_rng(72603).integers(c.BOOTS,size=(10000,c.BOOTS))
    for case in c.CASES:
        for i in range(c.BOOTS):
            group=[x for x in rows if x['case']==case and x['boot']==i]
            require(len(group)==49,'batch')
            for label in c.LABELS:
                require(sorted(x['position'] for x in group if x['label']==label)==list(range(7)),'positions')
            values=[effect([x for x in group if x['cycle']==j]) for j in range(7)]
            cycles.extend(dict(boot=i,case=case,cycle=j,**v) for j,v in enumerate(values))
            boots.append(dict(boot=i,case=case,**{k:median(v[k] for v in values) for k in values[0]}))
        for k in values[0]:
            v=np.array([b[k] for b in boots if b['case']==case])
            lo,hi=np.percentile(np.median(v[idx],axis=1),[2.5,97.5])
            summary.append(dict(case=case,metric=k,estimate=median(v),low=lo,high=hi,
                                positive=int(sum(v>0)),negative=int(sum(v<0)),minimum=min(v),maximum=max(v)))
    return cycles,boots,summary


def report(out):
    plan=read(out/'plan.json')
    require(plan['model']==c.profile(c.MODEL,'hardened') and plan['driver']==sha(Path(c.__file__))
            and plan['design']==json.loads(json.dumps(c.PLAN)),'plan')
    rows=[]
    events=[]
    for i in range(c.BOOTS):
        a,b=replay(out/f'{i:02}',i,plan['model'])
        rows.extend(a)
        events.extend(b)
        print(i,'PASS',flush=True)
    cycles,boots,summary=summarize(rows)
    for name,data in [('windows',rows),('events',events),('cycles',cycles),('boots',boots),('summary',summary)]:
        table(out/(name+'.csv'),data)
    print(len(rows),'windows',len(events),'IRQs',sum(x['ws'] for x in events),'from TEE')
    print('negative slopes',sum(x['slope']<0 for x in boots),'of',len(boots))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    report(parser.parse_args().out)
