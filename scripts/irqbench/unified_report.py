"""Reconstruct B, shared S and S-IRQ from the saved whole-xtest sessions."""
import argparse
from pathlib import Path
import re
from statistics import mean,median
from . import standard as s
from . import unified as u
from .xtest_native_report import OUTPUT
from .standard_report import STATUS,read,replay,paired,require,table


def verify(path,i,arm,model):
    cmd=read(path/'command.json')
    require('-icount' not in cmd and cmd[cmd.index('-smp')+1]=='1'
            and cmd[cmd.index('-d')+1]=='guest_errors','clock, hart or logging mismatch')
    for key in ('tee','linux','overlay'):
        require(any(x.startswith('loader,file='+str(s.ROOT/model['images'][key]['path'])+',') for x in cmd),key)
    rows=replay(path,i,model,expected=u.schedule(i,arm))
    parts=re.split(STATUS,(path/'serial.log').read_text())
    for j,row in enumerate(rows):
        hits=OUTPUT.findall(parts[4*j+2])
        require(len(hits)==1,'xtest statistics missing')
        a,b,us,sd,cv,speed=map(float,hits[0])
        require(a<=us==row['us']<=b and abs(100*sd/us-cv)<.01,'xtest output mismatch')
        row.update(arm=arm,min_us=a,max_us=b,sd_us=sd,cv_pct=cv,mib_s=speed)
    return rows


def summarize(rows):
    pairs=[]
    for i in range(u.PAIRS):
        for arm in 'BS':
            require([(x['case'],x['dose']) for x in rows if x['boot']==i and x['arm']==arm]
                    ==list(u.schedule(i,arm)),'missing batch or wrong order')
        for case in s.CASES:
            a=[x for x in rows if x['boot']==i and x['case']==case]
            pair=dict(boot=i,case=case,order=u.order(i))
            for arm in 'BS':
                zero=[x['us'] for x in a if x['arm']==arm and not x['dose']]
                require(len(zero)==3,'three zero batches')
                for j,t in enumerate(zero):
                    pair[f'{arm}_zero{j+1}_us']=t
                pair[arm]=median(zero)
                pair[arm+'_noise']=100*(zero[1]/mean([zero[0],zero[2]])-1)
            pair['B2']=100*(pair['S']/pair['B']-1)
            for x in a:
                if x['dose']:
                    d=x['dose']
                    pair[f'IRQ{d}']=x['us']
                    pair[f'D{d}']=100*(x['us']/pair['S']-1)
            pairs.append(pair)
    # Validate the shared denominator against all three saved raw measurements.
    for pair in pairs:
        for arm in 'BS':
            require(pair[arm]==median(pair[f'{arm}_zero{j}_us'] for j in (1,2,3)), 'unrecoverable zero')
        for d in s.DOSES[1:]:
            require(pair[f'D{d}']==100*(pair[f'IRQ{d}']/pair['S']-1),'denominator mismatch')
    b2=[]
    load=[]
    for case in s.CASES:
        group=[r for r in pairs if r['case']==case]
        for d in s.DOSES:
            key=f'D{d}' if d else 'B2'
            x,y=('S',f'IRQ{d}') if d else ('B','S')
            stats=paired([r[x] for r in group],[r[y] for r in group])
            stats['negative']=sum(r[key]<0 for r in group)
            for order in ('BS','SB'):
                stats[order]=median(r[key] for r in group if r['order']==order)
            if not d:
                b2.append(dict(case=case,**stats))
                continue
            require(stats['base']==b2[-1]['test'],'S reference mismatch')
            load.append(dict(case=case,dose=d,**stats))
    return pairs,b2,load


def report(out):
    plan=read(out/'plan.json')
    require(plan==u.plan(),'plan or image mismatch')
    link=read(u.OUT/'link.json')
    require(all(s.sha(s.ROOT/p)==h for p,h in link['inputs'].items()),'link input changed')
    b,h=link['commands'][-2:]
    require(len(b)==len(h) and len([1 for x,y in zip(b,h) if x!=y])==2,'unexpected link differences')
    rows=[]
    audit=[]
    for i in range(u.PAIRS):
        last=0
        for arm in u.order(i):
            path=out/f'{i:02}-{arm}'
            raw=read(path/'raw.json')
            require(raw['arm']==arm and last<=raw['started']<raw['ended'],'pair order')
            last=raw['ended']
            one=verify(path,i,arm,plan['models'][arm])
            logs=(path/'qemu.log').read_text().splitlines()
            invalid=[x for x in logs if 'Invalid ' in x]
            audit.append(dict(boot=i,arm=arm,start=raw['started'],end=last,
                    vcpu=raw['pins']['vcpu'][0],batches=len(one),ree=sum(x['ree'] for x in one),
                    tee=sum(x['tee'] for x in one),invalid_lines=len(invalid)))
            rows.extend(one)
            print(i,arm,'PASS',flush=True)
    pairs,b2,load=summarize(rows)
    require(len(rows)==792 and sum(x['ree']+x['tee'] for x in rows)==111600,'coverage')
    for name,data in [('audit',audit),('trials',rows),('pairs',pairs),('B2',b2),('D',load)]:
        table(out/(name+'.csv'),data)
    print(len(rows),'batches',sum(x['ree'] for x in rows),'REE',sum(x['tee'] for x in rows),'TEE')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    report(parser.parse_args().out)
