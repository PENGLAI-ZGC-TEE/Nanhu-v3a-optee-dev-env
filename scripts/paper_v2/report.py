"""Read-only experiment replay, paired statistics and publication outputs."""
import csv
import json
import platform
from collections import defaultdict
import numpy as np

from .build import HERE, ROOT, put, sha
from .checks import NAMES, STAGES, boot, permissions, require


def table(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def stats(x):
    m,p95,p99=np.quantile(x,[.5,.95,.99])
    return dict(n=len(x),mean=float(np.mean(x)),median=float(m),p95=float(p95),
                p99=float(p99),maximum=float(np.max(x)))


def interval(x):
    # Cluster/paired bootstrap: one scalar per boot, never individual events.
    vals=np.asarray(x)
    rng=np.random.default_rng(4520)
    resampled=rng.choice(vals,(10000,len(vals)),replace=True)
    lo,hi=np.quantile(np.median(resampled,axis=1),[.025,.975])
    return dict(estimate=float(np.median(vals)),low=float(lo),high=float(hi))


def paired(perf):
    groups=defaultdict(dict)
    for row in perf:
        key=(row['boot'],row['arm'])
        v=groups[row['test']]
        require(key not in v,'duplicate measurement')
        v[key]=row
    records=[]
    for test,vals in sorted(groups.items()):
        require(len(vals)==30,'missing paired data '+test)
        for num,den in [('B1','B0'),('B2','B1')]:
            for metric in ('us','mib_s'):
                if vals[0,num][metric] is None:
                    continue
                arr=np.array([[vals[i,a][metric] for a in [den,num]] for i in range(10)])
                require(np.all(arr>0),'nonpositive measurement')
                change=(arr[:,1]/arr[:,0]-1)*(100 if metric=='us' else -100)
                records.append(dict(test=test,metric=metric,contrast=num+'/'+den,
                                    reference=np.median(arr[:,0]),observed=np.median(arr[:,1]),
                                    **interval(change)))
    return records


def load(out):
    manifest=json.loads((out/'manifest.json').read_text())
    model=ROOT/manifest['model']
    seen={}
    data={}
    perf=[]
    audit=[]
    for suite in NAMES:
        data[suite]={}
        suffix=['-B0','-B1','-B2'] if suite.startswith('E9') else (
            ['-0','-1'] if suite=='calibration' else [''])
        for i in range(3 if suite.startswith('E10') else 10):
            for tail in suffix:
                tag=f'{i:02}'+tail
                path=out/suite/tag
                row=dict(suite=suite,tag=tag,result='PASS',reason='')
                try:
                    r=json.loads((path/'raw.json').read_text())
                    if 'error' in r:
                        row.update(result='ERROR',reason=r['error'][-300:])
                        continue
                    group='baseline' if tail=='-B0' else 'hardened'
                    m=r['model']
                    ref=manifest['images'][group]
                    require(r['group']==group and m['snapshot']==ref['snapshot'],'model')
                    require(m['images'].keys()==ref['images'].keys(),'image inventory')
                    for k,v in m['images'].items():
                        p=ROOT/v['path']
                        if p not in seen:
                            seen[p]=sha(p)
                        require(seen[p]==v['sha256'],'checksum '+k)
                        if suite=='calibration' and tail=='-0' and k=='qemu':
                            require(v!=ref['images'][k],'missing control')
                        else:
                            require(v==ref['images'][k],'image changed '+k)
                    perf.extend(boot(path,r))
                    data[suite][tag]=r
                except (FileNotFoundError,KeyError,IndexError) as e:
                    row.update(result='INCOMPLETE',reason=str(e))
                except (ValueError,TypeError) as e:
                    row.update(result='FAIL',reason=str(e))
                finally:
                    audit.append(row)
    return manifest,model,data,perf,audit


def results(data,perf):
    samples=[]
    latency=[]
    for world in (0,1):
        for tag,r in data['E8-latency'].items():
            times=np.array([[x['t'+str(i)] for i in range(7)] for x in r['raw']
                            if x['world']==world])
            stages=np.diff(times,axis=1)/10
            total=(times[:,6]-times[:,0])/10
            for i,values in enumerate(stages):
                samples.append(dict(world=world,boot=tag,index=i,warmup=int(i<20),
                                    **dict(zip(STAGES,values)),total=total[i]))
        sel=[x for x in samples if not x['warmup'] and x['world']==world]
        for key in STAGES+['total']:
            values=[x[key] for x in sel]
            medians=[np.median(values[i:i+200]) for i in range(0,2000,200)]
            latency.append(dict(world=world,stage=key,**stats(values),**interval(medians)))
    workloads=[]
    for tag,r in data['E4-integrity'].items():
        for t in r['raw']:
            a,b=t['before'],t['after']
            ev=t['events']
            hz=(len(ev)-1)*1e7/(ev[-1]['t0']-ev[0]['t0']) if ev else 0
            workloads.append(dict(boot=tag,hz=t['rate'],observed_hz=hz,overlap=len(ev),
                                  loops=b[6]-a[6],sha_errors=b[7]-a[7],aes_errors=b[8]-a[8],
                                  gpr_errors=b[9]-a[9],memory_errors=t['status']['memory_errors'],
                                  compute_errors=t['status']['workload_errors']))
    cal=[]
    for tag,r in data['calibration'].items():
        x=np.array(r['raw'][20:])
        cal.append(dict(tag=tag,read_pair_us=np.median(x[:,1]-x[:,0])/10,
                        observed_us=np.median(x[:,2]-x[:,1])/10))
    routes=[]
    context=[]
    for tag,r in data['E1-routing'].items():
        for x in r['raw']:
            routes.append(dict(boot=tag,index=x['index'],world=x['world'],irq=x['irq'],
                ctx=x['ctx'],ws=x['ws'],security=x['sec'],sequence=x['sequence'],
                handler='OP-TEE' if x['sec'] else ('drop' if x['ws'] else 'Linux'),
                **{k:x[k] for k in ['gpr','pc','privilege','satp','sie']}))
    for suite in ('E1-routing','E4-integrity'):
        for tag,r in data[suite].items():
            ev=r['raw'] if suite=='E1-routing' else [x for t in r['raw'] for x in t['events']]
            context.append(dict(suite=suite,boot=tag,returns=len(ev),
                gpr_mismatch=sum(x['gpr']!=0 for x in ev),
                **{k+'_mismatch':sum(x[k]!=1 for x in ev) for k in ['pc','privilege','satp','sie']}))
    series=[dict(boot=tag,index=x['index'],sequence=x['sequence'],accepted=x['state']['events'],
                 rejected=x['state']['unexpected_events'],last=x['state']['last_sequence'])
            for tag,r in data['E3-sequence'].items() for x in r['raw']]
    machine=[dict(boot=tag,**x) for tag,r in data['E5-state-machine'].items() for x in r['raw']]
    stability=[]
    for tag,r in data['E10-stability'].items():
        for j,c in enumerate(r['checks']):
            window=r['raw'][j*100:(j+1)*100]
            stability.append(dict(boot=tag,count=c['events'],digest=c['digest'],
                elapsed_s=(window[-1]['t6']-r['raw'][0]['t0'])/1e7,
                **stats([(v['t6']-v['t0'])/10 for v in window])))
    return dict(routes=routes,context=context,sequence=series,machine=machine,stability=stability,
                samples=samples,latency=latency,workload=workloads,calibration=cal,
                business=perf,paired=paired(perf))


def inventory(out):
    paths=[out/'manifest.json',*sorted((out/'environment').glob('*.diff'))]
    for name in NAMES:
        paths.extend(sorted((out/name).glob('*/*')))
    paths.extend(ROOT/f'build/evidence/examples/{g}/A{i}/result.json'
                 for g in ['baseline','hardened'] for i in range(3,7))
    return {str(p.relative_to(ROOT)):sha(p) for p in paths if p.is_file()}


def outputs(out):
    files=[*(out/'report').glob('*'),*(out/'analysis').glob('*')]
    return {str(p.relative_to(out)):sha(p) for p in sorted(files)
            if p.is_file() and p.name!='outputs.json'}


def publish(out,verify=False):
    report=out/'report'
    ana=out/'analysis'
    audit_dir=ana/'audit.csv'
    if verify or (ana/'sources.json').exists():
        require(json.loads((ana/'sources.json').read_text())==inventory(out),'input evidence changed')
    if not verify:
        ana.mkdir(exist_ok=True)
        report.mkdir(exist_ok=True)
    meta,model,data,perf,audit=load(out)
    if not verify:
        table(audit_dir,audit)
    errors=[r for r in audit if r['result']!='PASS']
    require(not errors,str(errors[:5]))
    perms=permissions(model,[out/'E1-routing'/k for k in data['E1-routing']])
    tabs=results(data,perf)
    tabs['permissions']=perms
    if verify:
        from .verify import independent
        independent(out,tabs)
        require(json.loads((ana/'outputs.json').read_text())==outputs(out),'published files changed')
        print('Verified',len(audit),'boots and',len(perf),'business summaries')
        return
    for key,rows in tabs.items():
        table(ana/(key+'.csv'),rows)
    put(ana/'sources.json',inventory(out))
    put(ana/'replay.json',dict(python=platform.python_version(),numpy=np.__version__,
        scripts={p.name:sha(p) for p in [*HERE.glob('*.py'),ROOT/'scripts/irq_paper_v2.py']}))
    from .figures import draw
    from .chapter import write
    draw(report,data,tabs)
    write(report,data,tabs,meta)
    from .verify import independent
    independent(out,tabs)
    put(ana/'validation.json',dict(boots=len(audit),summaries=len(perf),
        replay='PASS',FP='SKIP',vector='SKIP'))
    put(ana/'outputs.json',outputs(out))
    print(report/'report.md')
