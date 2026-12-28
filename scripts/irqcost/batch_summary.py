"""Pool the two independent 12-pair runs. Do not pool repetitions as boots."""
import sys
from collections import Counter
from pathlib import Path
from statistics import mean
from . import analysis
from .report import paired
from paper_v2.build import sha, ROOT
from e9.check import require

def combined(base):
    rows=[]
    images=None
    for run in (base,base/'repeat'):
        for f,digest in analysis.read(run/'hashes.json').items():
            require(sha(ROOT/f)==digest,f)
        analysis.BASE=run
        models=analysis.read(run/'zero01/plan.json')['models']
        require(images is None or images==models,'repeat image mismatch')
        images=models
        rows.extend(dict(r,run=run.name) for r in analysis.zero_rows())
    require(len(rows)==192,'trial count')
    analysis.DEST=base/'report'
    stats=[]
    for alg in ('SHA256','AES-CBC'):
        for metric in ('xtest','command','syscall','outside'):
            a,b=[[mean(t[metric] for t in rows if t['run']==run and t['block']==i and
                       t['group']==g and t['algorithm']==alg)
                   for run in (base.name,'repeat') for i in range(12)] for g in ('baseline','hardened')]
            stats.append(dict(algorithm=alg,metric=metric,**paired(a,b)))
    analysis.write('combined_trials',rows)
    analysis.write('combined_summary',stats)
    print(*[r for r in stats if r['metric']=='xtest'],sep='\n')

def banks(base):
    result=[]
    prior=None
    for group,counts in [('original',{24,25}),('batch',{3,4})]:
        log=base/'checks'/group/'E1-routing/00/qemu.log'
        snaps=[s.split()[1:] for s in log.read_text().splitlines() if s.startswith('BANK ')]
        require(int(snaps[0][0])==9,'initial configuration')
        banks=Counter()
        for n,*bank in snaps[1:]:
            require(int(n) in counts and len(bank)==16,'unexpected switch')
            active=sum(int(x.split(':')[0])!=0 for x in bank)
            require(active in (8,9) and int(n)==min(counts)+active-8,'writes')
            banks[tuple(bank)]+=1
        require(len(banks)==2 and min(banks.values())>=100,'insufficient snapshots')
        require(prior is None or prior.keys()==banks.keys(),'different PMP layouts')
        prior=banks
        result.append((group,len(snaps)-1))
    print(result)

if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    banks(out)
    combined(out)
