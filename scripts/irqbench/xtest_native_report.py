"""Verify whole-batch xtest measurements and publish signed changes."""
import argparse
from pathlib import Path
import re
from statistics import mean, median
from . import xtest_native as n
from . import standard as s
from .standard_report import STATUS, read, replay, paired, require, table

# Keep the exact printed mean, CV and throughput for each individual run.
OUTPUT=re.compile(r'min=([\d.]+)us max=([\d.]+)us mean=([\d.]+)us stddev=([\d.]+)us '
                  r'\(cv ([\d.]+)%\) \(([\d.]+)MiB/s\)')


def verify(path,i,model):
    cmd=read(path/'command.json')
    require('-icount' not in cmd and cmd[cmd.index('-smp')+1]=='1','clock/CPU')
    for key in ('tee','linux','overlay'):
        require(any(x.startswith('loader,file='+str(s.ROOT/model['images'][key]['path'])+',') for x in cmd),key)
    rows=replay(path,i,model,expected=n.schedule(i))
    parts=re.split(STATUS,(path/'serial.log').read_text())
    for j,row in enumerate(rows):
        hits=OUTPUT.findall(parts[4*j+2])
        require(len(hits)==1,'expected exactly one xtest result')
        a,b,us,sd,cv,speed=map(float,hits[0])
        require(a<=us==row['us']<=b and abs(100*sd/us-cv)<.01,'xtest statistics')
        row.update(min_us=a,max_us=b,sd_us=sd,cv_pct=cv,mib_s=speed)
    return rows


def summarize(rows):
    samples=[]
    stats=[]
    for case in s.CASES:
        for i in range(n.BOOTS):
            batch=[x for x in rows if x['boot']==i and x['case']==case]
            require([x['dose'] for x in batch]==[d for k,d in n.schedule(i) if k==case],'order')
            zero=[x['us'] for x in batch if x['dose']==0]
            require(len(zero)==3,'three controls')
            center=median(zero)
            flanks=mean([zero[0],zero[2]])
            for x in batch[1:-1]:
                a=center if x['dose'] else flanks
                samples.append(dict(boot=i,case=case,dose=x['dose'],start_us=zero[0],rotated_us=zero[1],
                                    end_us=zero[2],zero_median=center,base=a,test=x['us'],
                                    pct=100*(x['us']-a)/a,flank_pct=100*(x['us']-flanks)/flanks))
        for d in s.DOSES:
            a=[x for x in samples if x['case']==case and x['dose']==d]
            require(len(a)==n.BOOTS,'complete boots')
            stats.append(dict(case=case,dose=d,**paired([x['base'] for x in a],[x['test'] for x in a]),
                              negative=sum(x['pct']<0 for x in a),flank_pct=median(x['flank_pct'] for x in a)))
    return samples,stats


def report(out):
    meta=read(out/'plan.json')
    require(meta==n.plan(),'image, driver or schedule mismatch')
    rows=[]
    for i in range(n.BOOTS):
        rows.extend(verify(out/f'{i:02}',i,meta['model']))
        print(i,'PASS',flush=True)
    samples,stats=summarize(rows)
    for name,data in [('trials',rows),('pairs',samples),('summary',stats)]:
        table(out/(name+'.csv'),data)
    print(len(rows),'whole xtest runs',sum(x['ree'] for x in rows),'REE',sum(x['tee'] for x in rows),'TEE')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    report(parser.parse_args().out)
