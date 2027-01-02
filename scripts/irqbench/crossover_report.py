"""Validate E7.3-D crossover runs, including both boundaries of every IRQ."""
import argparse
import json
import re
import struct
from pathlib import Path
from statistics import median
import numpy as np

from . import crossover as c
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
        pos=offset+c.OFFSET
        last=progress(pos+c.LENGTH+2)
        require(last==w['at'] and last-pos<500,'ring validity')
        idx=start+1+pos
        require(previous<stamp(idx)==w['begin']<stamp(idx+c.LENGTH)==w['finish'],'clock')
        previous=w['finish']
    require(counter()==t['last']==start+1+c.N,'setup plus 5000 calls')
    return seq


def pair_rows(boot,t):
    for pair in range(10):
        group=t['windows'][pair*2:pair*2+2]
        a,b=sorted(group,key=lambda w:w['arm'])
        require((a['arm'],b['arm'])==(0,1),'missing control')
        x,y=[w['finish']-w['begin'] for w in (a,b)]
        require(min(x,y)>0,'duration')
        yield dict(boot=boot,case=t['case'],dose=t['dose'],pair=pair,
                   loaded_first=group[0]['arm'],base_ticks=x,test_ticks=y,pct=(y-x)*100/x)

def replay(path,i,model):
    raw=read(path/'raw.json')
    require('error' not in raw and raw['block']==i and raw['model']==model,'boot identity')
    cmd=read(path/'command.json')
    require(cmd[0]==str(ROOT/model['images']['qemu']['path']) and
            cmd[cmd.index('-bios')+1]==str(ROOT/model['images']['firmware']['path']), 'images')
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
    pairs=[]
    for j,(t,(case,dose)) in enumerate(zip(rows,c.schedule(i),strict=True)):
        require((t['case'],t['dose'],t['cmd'])==(case,dose,'xtest '+c.CASES[case]),'schedule')
        output=parts[4*j+2]
        require(c.measured(case,output)==t['us'] and output.count('__SEC_RC__0')==2,'serial result')
        end=check_slots(tx,model['trace'],t,i,seq)
        require(seq==t['before']['events']==t['before']['last_sequence'] and
                end==seq+10*dose==t['after']['events']==t['after']['last_sequence'],'event count')
        events=pv[seq:end]
        require(len(events)==10*dose,'missing return')
        for w in t['windows']:
            for _ in range(w['arm']*dose):
                e=pv[seq]
                check_event(e,w,prev)
                require(e['t6']<w['finish'],'return at next boundary')
                prev=e['t6']
                seq+=1
        pairs.extend(pair_rows(i,t))
        ticks=sum(w['finish']-w['begin'] for w in t['windows'] if w['arm'])
        spans=sum(e['t6']-e['t0'] for e in events)
        require(0<=spans<=ticks,'overlapping intervals')
        trials.append(dict(path_pct=100*spans/ticks,path_ticks=spans,window_ticks=ticks,boot=i,case=case,dose=dose,xtest_us=t['us'],irq=len(events),
                           tee=sum(e['ws']==1 for e in events),
                           max_lag=max(slot[0]-k*c.STRIDE-target for k,w in enumerate(t['windows'])
                                       for target,slot in zip(c.TARGETS,w['slots']))))
    require(next(tx,None) is None and seq==len(pv)==3720,'log coverage')
    return pairs,trials


def resamples(rounds):
    # Each bootstrap sample preserves the 12 boots per round.
    rng=np.random.default_rng(72603)
    return np.hstack([i*c.BOOTS+rng.integers(c.BOOTS,size=(10000,c.BOOTS)) for i in range(rounds)])


def summarize(pairs,rounds=1):
    blocks=[]
    stats=[]
    idx=resamples(rounds)
    for case in c.CASES:
        for dose in c.DOSES:
            subset=[r for r in pairs if r['case']==case and r['dose']==dose]
            group=[]
            for i in range(c.BOOTS*rounds):
                a=[r for r in subset if r['boot']==i]
                require(sorted(x['pair'] for x in a)==list(range(10)) and
                        sum(x['loaded_first'] for x in a)==5,'unbalanced')
                group.append(dict(case=case,dose=dose,boot=i,pct=median(x['pct'] for x in a),
                    pooled=100*(sum(x['test_ticks'] for x in a)/sum(x['base_ticks'] for x in a)-1),
                    ab=median(x['pct'] for x in a if not x['loaded_first']),
                    ba=median(x['pct'] for x in a if x['loaded_first'])))
            blocks.extend(group)
            p=np.array([r['pct'] for r in group])
            lo,hi=np.percentile(np.median(p[idx],axis=1),[2.5,97.5])
            stats.append(dict(case=case,dose=dose,n=len(p),pct=median(p),low=lo,high=hi,
                              positive=int(sum(p>0)),negative_pairs=sum(x['pct']<0 for x in subset),
                              **{k:median(x[k] for x in group) for k in ['pooled','ab','ba']}))
    return blocks,stats


def checks(blocks,trials,stats,rounds=1):
    """Secondary diagnostics. Do not constrain the sign or the intercept."""
    idx=resamples(rounds)
    def interval(values):
        require(len(values)==c.BOOTS*rounds,'boot count')
        lo,hi=np.percentile(np.median(np.array(values)[idx],axis=1),[2.5,97.5])
        return median(values),lo,hi

    for row in stats:
        values=[x['path_pct'] for x in trials if (x['case'],x['dose'])==(row['case'],row['dose'])]
        row['path_pct'],row['path_low'],row['path_high']=interval(values)
    trends=[]
    for case in c.CASES:
        rates=[]
        for i in range(c.BOOTS*rounds):
            a=[r for r in blocks if r['case']==case and r['boot']==i]
            require([r['dose'] for r in a]==list(c.DOSES),'density order')
            rates.append(np.polyfit(np.array(c.DOSES)/2,[r['pct'] for r in a],1)[0])
        rate,lo,hi=interval(rates)
        trends.append(dict(case=case,rate=rate,low=lo,high=hi,positive=sum(x>0 for x in rates)))
    return trends


def report(out):
    plan=read(out/'plan.json')
    require(plan['model']==c.profile(c.MODEL,'hardened') and plan['driver']==sha(Path(c.__file__))
            and plan['estimator']==c.ESTIMATOR and plan['cases']==c.CASES and
            plan['targets']==list(c.TARGETS) and plan['pins']==[list(p) for p in c.PINS] and
            plan['schedule']==[[list(x) for x in c.schedule(i)] for i in range(c.BOOTS)],'plan')
    pairs=[]
    trials=[]
    for i in range(c.BOOTS):
        a,b=replay(out/f'{i:02}',i,plan['model'])
        pairs.extend(a)
        trials.extend(b)
        print(i,'PASS',flush=True)
    blocks,stats=summarize(pairs)
    trends=checks(blocks,trials,stats)
    for name,rows in [('trends',trends),('pairs',pairs),('trials',trials),('blocks',blocks),('summary',stats)]:
        table(out/(name+'.csv'),rows)
    print(len(trials),'batches',len(pairs),'pairs',sum(x['irq'] for x in trials),'IRQ',
          sum(x['tee'] for x in trials),'from TEE')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    report(parser.parse_args().out)
