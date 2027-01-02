"""Separate zero-injection B/S comparison without the E7.3-D event observer."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import re
import time
import traceback

import e7.quiet  # disable guest_errors in this dedicated performance process
from . import standard as s
from .standard_report import read, table, paired, require, STATUS

MAIN=s.ROOT/'build/e7priority/main'


def collect(args):
    out,i=args
    io,cpu,driver=s.PINS[i]
    os.sched_setaffinity(0,{driver})
    for arm in ('BS' if i<6 else 'SB'):
        p=out/f'{i:02}-{arm}'
        p.mkdir()
        m=s.profile(MAIN,arm)
        r=dict(arm=arm,boot=i,model=m,trials=[],started=time.time())
        g=s.Trace(m,p)
        try:
            g.boot()
            r['pins']=g.pins(io,cpu)
            for case in s.order(tuple(s.CASES),i):
                before=g.status()
                first=g.counter()
                text=g.command('xtest '+s.CASES[case],timeout=80)
                last=g.counter()
                require(last-first==s.N+1, 'setup and measured count')
                row=dict(case=case,us=s.measured(case,text),first=first,last=last,
                         before=before,after=g.status())
                r['trials'].append(row)
                print(i,arm,case,row['us'],flush=True)
            r['pins_end']=g.pins(io,cpu,apply=False)
        except Exception:
            r['error']=traceback.format_exc()
            traceback.print_exc()
            raise
        finally:
            g.close()
            r['ended']=time.time()
            s.put(p/'raw.json',r)


def analyze(out):
    models={g:s.profile(MAIN,g) for g in 'BS'}
    b,a=(models[g]['images'] for g in 'BS')
    require({k for k in b if b[k]['sha256']!=a[k]['sha256']}=={'qemu','firmware','dtb'},'images')
    values={}
    rows=[]
    for i in range(12):
        last=0
        for arm in ('BS' if i<6 else 'SB'):
            p=out/f'{i:02}-{arm}'
            r=read(p/'raw.json')
            require(r['model']==models[arm] and r['started']>=last and 'error' not in r,'model/order')
            last=r['ended']
            pins=dict(zip(('io','vcpu','driver'),[[x] for x in s.PINS[i]]))
            require(r['pins']==r['pins_end']==pins,'affinity')
            cmd=read(p/'command.json')
            images=models[arm]['images']
            require('-d' not in cmd and cmd[0]==str(s.ROOT/images['qemu']['path']) and
                    cmd[cmd.index('-bios')+1]==str(s.ROOT/images['firmware']['path']),'command')
            serial=(p/'serial.log').read_text()
            parts=re.split(STATUS,serial)
            require('writel ' not in (p/'qtest.log').read_text(),'unexpected injection')
            require([json.loads(x) for x in parts[1::2]]==
                    [t[k] for t in r['trials'] for k in ('before','after')],'serial')
            for j,(t,case) in enumerate(zip(r['trials'],s.order(tuple(s.CASES),i),strict=True)):
                require(t['case']==case and t['last']-t['first']==s.N+1 and
                        t['us']==s.measured(case,parts[4*j+2]),'case')
                require(not any(t[z][k] for z in ('before','after') for k in
                        ('unexpected_events','events','memory_errors','workload_errors')),'status')
                values[i,arm,case]=t['us']
                rows.append(dict(boot=i,arm=arm,case=case,us=t['us']))
    stats=[dict(case=k,**paired(*[[values[i,g,k] for i in range(12)] for g in 'BS'])) for k in s.CASES]
    table(out/'trials.csv',rows)
    table(out/'summary.csv',stats)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--replay',action='store_true')
    args=parser.parse_args()
    if not args.replay:
        args.out.mkdir(parents=True)
        with ProcessPoolExecutor(12) as pool:
            list(pool.map(collect,[(args.out,i) for i in range(12)]))
    analyze(args.out)
