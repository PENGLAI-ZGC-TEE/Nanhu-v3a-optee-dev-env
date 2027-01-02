"""Validate E7.3-D fixed-clock runs, including both boundaries of every IRQ."""
import argparse
import json
import re
import struct
from pathlib import Path
from statistics import median
import numpy as np

from . import fixed_clock as c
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
    for j,(w,arm) in enumerate(zip(t['windows'],c.arms(boot,t['case'],t['dose']),strict=True)):
        require(arm==w['arm'],'order mismatch')
        pulse=c.active(arm*t['dose'])
        offset=c.STRIDE*j
        pos=offset+c.OFFSET
        idx=start+1+pos
        last=progress(pos+5)
        require(last==w['start_at'] and last-pos<450,'ring start')
        require(previous<stamp(idx)==w['begin'],'start clock')
        for k,(target,slot) in enumerate(zip(c.TARGETS,w['slots'],strict=True)):
            done=progress(offset+target)
            require(last<=done<offset+c.OFFSET+c.LENGTH and done==slot[0],'late slot')
            last=done
            req,_=next(tx)
            if k in pulse:
                seq+=1
                require(req==['writel','0x30003000',hex(2*seq+1)] and slot[1]==seq,'injection')
            else:
                require(req==['readl','0x30003004'] and slot[1]==0,'sham')
        last=progress(pos+c.LENGTH+2)
        require(last==w['at'] and last-pos-c.LENGTH<450,'ring validity')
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
    if c.CLOCK:
        require(cmd.count('-icount')==1 and cmd[cmd.index('-icount')+1]==c.CLOCK[1],'clock')
    else:
        require('-icount' not in cmd,'unexpected clock')
    for key in ('linux','tee','overlay'):
        require(any(x.startswith('loader,file='+str(ROOT/model['images'][key]['path'])+',') for x in cmd),key)
    pins=dict(zip(('io','vcpu','driver'),[[x] for x in c.PINS[i]]))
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
    for j,(t,(case,dose)) in enumerate(zip(rows,c.schedule(i),strict=True)):
        require((t['case'],t['dose'],t['cmd'])==(case,dose,'xtest '+c.CASES[case]),'schedule')
        output=parts[4*j+2]
        require(c.measured(case,output)==t['us'] and output.count('__SEC_RC__0')==2,'serial result')
        end=check_slots(tx,model['trace'],t,i,seq)
        require(seq==t['before']['events']==t['before']['last_sequence'] and
                end==seq+dose==t['after']['events']==t['after']['last_sequence'],'event count')
        events=pv[seq:end]
        require(len(events)==dose,'missing return')
        for w in t['windows']:
            for _ in range(w['arm']*dose):
                e=pv[seq]
                check_event(e,w,prev)
                require(e['t6']<w['finish'],'return at next boundary')
                event_rows.append(dict(boot=i,case=case,dose=dose,sequence=seq+1,**e,
                                       handler=e['t6']-e['t1'],waiting=e['t1']-e['t0']))
                prev=e['t6']
                seq+=1
        trials.append(measure(i,t,events))
    require(next(tx,None) is None and seq==len(pv)==3720,'log coverage')
    return trials,event_rows


def measure(boot,t,events):
    a,b=sorted(t['windows'],key=lambda w:w['arm'])
    require([a['arm'],b['arm']]==[0,1],'missing arm')
    x,y=[w['finish']-w['begin'] for w in (a,b)]
    handler=sum(e['t6']-e['t1'] for e in events)
    wait=sum(e['t1']-e['t0'] for e in events)
    require(min(x,y)>0 and 0<=handler+wait<=y,'clocks')
    lag=max(done-j*c.STRIDE-target for j,w in enumerate(t['windows'])
            for target,(done,_) in zip(c.TARGETS,w['slots'],strict=True))
    return dict(boot=boot,case=t['case'],dose=t['dose'],density=t['dose']//20,
                loaded_first=t['windows'][0]['arm'],base_ticks=x,test_ticks=y,
                delta_ticks=y-x,pct=100*(y-x)/x,handler_ticks=handler,
                handler_pct=100*handler/y,wait_ticks=wait,max_lag=lag,
                xtest_virtual_us=t['us'],tee=sum(e['ws']==1 for e in events))


def summarize(rows):
    stats=[]
    idx=np.random.default_rng(72603).integers(12,size=(10000,12))
    for case in c.CASES:
        for dose in c.DOSES:
            a=[r for r in rows if (r['case'],r['dose'])==(case,dose)]
            require(sorted(r['boot'] for r in a)==list(range(12)) and
                    sum(r['loaded_first'] for r in a)==6,'balance')
            v=np.array([r['pct'] for r in a])
            lo,hi=np.percentile(np.median(v[idx],axis=1),[2.5,97.5])
            stats.append(dict(case=case,density=dose//20,dose=dose,n=len(a),
                              pct=median(v),low=lo,high=hi,negative=int(sum(v<0)),
                              zero=int(sum(v==0)),minimum=min(v),maximum=max(v),
                              mean=np.mean(v),handler_pct=median(r['handler_pct'] for r in a),
                              first=median(r['pct'] for r in a if r['loaded_first']),
                              last=median(r['pct'] for r in a if not r['loaded_first'])))
    return stats


def report(out):
    plan=read(out/'plan.json')
    require(plan['model']==c.profile(c.MODEL,'hardened') and plan['driver']==sha(Path(c.__file__))
            and plan['estimator']==c.ESTIMATOR and plan['cases']==c.CASES and
            plan['design']==json.loads(json.dumps(c.PLAN)) and
            plan['targets']==list(c.TARGETS) and plan['pins']==[list(p) for p in c.PINS] and
            plan['schedule']==[[list(x) for x in c.schedule(i)] for i in range(c.BOOTS)],'plan')
    trials=[]
    events=[]
    for i in range(c.BOOTS):
        a,b=replay(out/f'{i:02}',i,plan['model'])
        trials.extend(a)
        events.extend(b)
        print(i,'PASS',flush=True)
    stats=summarize(trials)
    table(out/'trials.csv',trials)
    table(out/'events.csv',events)
    table(out/'summary.csv',stats)
    print(len(trials),'trials',len(events),'IRQ',sum(r['tee'] for r in trials),'from TEE')
    for d in c.DOSES:
        v=[r['pct'] for r in trials if r['dose']==d]
        print(d,'negative',sum(x<0 for x in v),'/',len(v),'min',min(v))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    report(parser.parse_args().out)
