#!/usr/bin/env python3
"""Single-hart Nanhu paper experiments. Never reuse a boot directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import sys

from paper_v2.build import ROOT, HERE, build, sha, put
from paper_v2.collect import (capture, profile, routing, sequences, integrity,
                             multisource, business, sizes, calibrate)

SUITES = {'security':['E1-routing','E3-sequence','E5-state-machine'],
          'context':['E4-integrity'], 'stability':['E10-stability'],
          'performance':['E8-latency','calibration','E9-xtest','E9-storage','E9-sizes']}


def preflight(out,model):
    env=out/'environment'
    env.mkdir(parents=True,exist_ok=True)
    inputs={x:profile(model,x) for x in ('baseline','hardened')}
    files=[ROOT/'scripts/irq_paper_v2.py', ROOT/'scripts/run_irq_security.py',
           *HERE.glob('*.py'), *HERE.glob('*.h'),ROOT/'rootfs/usr/bin/xtest',
           model/'commands.json',model/'tee-build/conf.mk']
    def cmd(*args):
        return subprocess.check_output(args,cwd=ROOT,text=True)
    meta=dict(model=str(model.relative_to(ROOT)),images=inputs,seed=4520,
              git=cmd('git','rev-parse','HEAD'),submodules=cmd('git','submodule','status'),
              python=sys.version,compiler=cmd('riscv64-linux-gnu-gcc','--version'),
              qemu=cmd(str(model/'qemu'),'--version'),
              hashes={str(p.relative_to(ROOT)):sha(p) for p in files})
    if (out/'manifest.json').exists():
        if json.loads((out/'manifest.json').read_text())['images']!=inputs:
            raise ValueError('different models in one run')
        return
    for repo in ['.','linux','qemu','optee_os','opensbi']:
        (env/(('root' if repo=='.' else repo)+'.diff')).write_text(
            cmd('git','-C',repo,'diff','HEAD','--binary'))
    put(out/'manifest.json',meta)


def jobs(name,i):
    if name.startswith('E9'):
        labels=['B0','B1','B2']
        random.Random(4520+i).shuffle(labels)
        for label in labels:
            yield f'{i:02}-{label}', 'baseline' if label=='B0' else 'hardened', (
                (sizes,i,label) if name=='E9-sizes' else (business,i,label,name=='E9-storage'))
    elif name=='calibration':
        for enabled in (i%2,1-i%2):
            yield f'{i:02}-{enabled}', 'hardened', (calibrate,) if enabled else (calibrate,True)
    else:
        yield f'{i:02}', 'hardened', {
            'E1-routing':(routing,100),'E3-sequence':(sequences,),
            'E4-integrity':(integrity,i),'E5-state-machine':(multisource,),
            'E8-latency':(routing,220,True),'E10-stability':(routing,10000,False,True)}[name]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['build','preflight',*SUITES,'report','verify','all'])
    p.add_argument('--model',type=Path,default=ROOT/'build/paper-security-v2/model01')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--only',nargs='+',choices=sum(SUITES.values(),[]))
    p.add_argument('--workers',type=int,choices=range(1,11),default=1)
    args=p.parse_args()
    out,model=args.out.resolve(),args.model.resolve()
    action=args.action
    if action=='build':
        build(out)
        return
    if action not in ('report','verify'):
        preflight(out,model)
    for name in (sum(SUITES.values(),[]) if action=='all' else SUITES.get(action,[])):
        if args.only and name not in args.only:
            continue
        def run(i):
            for tag,group,params in jobs(name,i):
                path=out/name/tag
                if not (path/'raw.json').exists():
                    capture(model,path,group,*params)
                if 'error' in json.loads((path/'raw.json').read_text()):
                    raise RuntimeError(str(path))
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(run,range(3 if name.startswith('E10') else 10)))
    if action in ('report','verify','all'):
        from paper_v2.report import publish
        publish(out,action=='verify')


if __name__=='__main__':
    main()
