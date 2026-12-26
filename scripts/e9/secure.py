"""Separate, explicitly interruptible trusted SHA-256 workload, single hart."""
import struct
import hashlib
import itertools
import json
import os
import random
import shutil
import subprocess as sp
import time
import traceback

from .collect import Trace, SEED, DOSES
from .model import HERE, ROOT, DEFAULT, edit, profile, put, sha

TARGETS=list(range(100,1900,150))


def build_secure(out,base=DEFAULT):
    m=profile(base,'hardened')
    out.mkdir(parents=True)
    src=out/'optee'
    shutil.copytree(base/'optee',src,symlinks=True)
    pta=src/'core/pta/nanhu_irq_security.c'
    code=pta.read_text()
    digest=hashlib.sha256(bytes(1024)).digest()
    header=(HERE/'secure.h').read_text().replace('REFERENCE_DIGEST',','.join(map(str,digest)))
    # Retain the workload's native interrupt policy. Change only the payload.
    code=code.replace('#include "workload.h"','#include "workload.h"\n'+header)
    def splice(text, start, end, body):
        i=text.index(start)
        j=text.index(end,i)
        return text[:i]+body+text[j:]
    code=splice(code,'uint64_t value = 7','if (cmd == IRQ_SECURITY_STATUS)','\n\t')
    code=splice(code,'for (i = 0; i < 16; i++)','old = thread_mask_exceptions', '''for (i = 0; i < 20; i++)
        if (!sha_trial(0))
            return TEE_ERROR_GENERIC;
    sha_windows[0][0] = 0;
    sha_windows[0][1] = 0;
    ''')
    code=splice(code,'deadline = status.workload_start_tick','thread_mask_exceptions(THREAD_EXCP_ALL);','''thread_unmask_exceptions((old | THREAD_EXCP_FOREIGN_INTR) &
                             ~THREAD_EXCP_NATIVE_INTR);
    for (i = 1; i <= TRIALS; i++) {
        if (!sha_trial(i))
            status.workload_errors++;
        sha_windows[0][0] = i;
    }
    ''')
    code=splice(code,'/* Independent affine','status.digest = check();','')
    pta.write_text(code)
    target=out/'tee-build'
    cmd=['make','-C',str(src),'O='+str(target),'-j12','ARCH=riscv','PLATFORM=nanhu',
         'CFG_NANHU_IRQ_SECURITY_TEST=y','CROSS_COMPILE=riscv64-linux-gnu-']
    put(out/'compile.json',dict(command=cmd,source=sha(pta),reference=digest.hex()))
    with (out/'build.log').open('w') as log:
        sp.run(cmd,check=True,stdout=log,stderr=sp.STDOUT)
    syms=sp.check_output(['riscv64-linux-gnu-nm',target/'core/tee.elf'],text=True)
    for key,name in [('trace','sha_windows'),('snapshot','paper_v2')]:
        m[key]=int(next(s.split()[0] for s in syms.splitlines() if s.endswith(' '+name)),16)
    image=target/'core/tee.bin'
    m['images']['tee']=dict(path=str(image.relative_to(ROOT)),sha256=sha(image))
    (out/'hardened').mkdir()
    put(out/'hardened/manifest.json',m)


def collect_secure(out,model,cpus=(24,23,25)):
    os.sched_setaffinity(0,{cpus[2]})
    m=profile(model,'hardened')
    out.mkdir(parents=True)
    order=list(itertools.permutations(DOSES))*2
    random.Random(SEED).shuffle(order)
    put(out/'plan.json',dict(model=m,order=order,cpus=cpus,reference=hashlib.sha256(bytes(1024)).hexdigest(),
        inputs={str(p.relative_to(ROOT)):sha(p) for p in [HERE/'secure.py',HERE/'secure.h',model/'compile.json']}))
    for i,doses in enumerate(order):
        path=out/f'{i:02}'
        path.mkdir()
        g=Trace(m,path)
        r=dict(trials=[],started=time.time())
        try:
            g.boot()
            r['affinity']=g.pins(*cpus[:2])
            r['initial']=g.status()
            for dose in doses:
                row=dict(dose=dose,slots=[])
                r['trials'].append(row)
                g.begin()
                deadline=time.monotonic()+3
                for j,target in enumerate(TARGETS):
                    while (count:=g.counter())<target:
                        if time.monotonic()>deadline:
                            raise TimeoutError(count)
                        time.sleep(.0005)
                    if j in DOSES[dose]:
                        g.seq+=1
                        g.inject(45,g.seq)
                        seq=g.seq
                    else:
                        g.readl(0x30003004)
                        seq=0
                    row['slots'].append([target,count,seq])
                row['status']=g.end()
                if row['status']['events']!=g.seq or g.counter()!=2048:
                    raise RuntimeError(row['status'])
                # Copy only after the timed workload has returned.
                row['windows']=[]
                for j in range(0,2048,128):
                    data=g.qtest(f'read {g.trace+16*(1+j):#x} 2048').split()[1]
                    row['windows'].extend(struct.iter_unpack('<QQ',bytes.fromhex(data[2:])))
            r['affinity_end']=g.pins(*cpus[:2],apply=False)
        except Exception:
            r['error']=traceback.format_exc()
            raise
        finally:
            g.close()
            r['ended']=time.time()
            put(path/'raw.json',r)
        print(path.name,round(r['ended']-r['started'],2),flush=True)
