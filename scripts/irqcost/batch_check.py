"""Check both domains' effective PMP layouts on a diagnostic single-hart model."""
import json
import os
import shutil
import subprocess as sp
import sys
from collections import Counter
from pathlib import Path
from paper_v2.build import ROOT, sha, put, edit
from paper_v2 import collect as c, checks
from irqbench import integrity, audit
from pmpcost.build import MODEL, TREE

def observer(out):
    commands=json.loads((MODEL/'commands.json').read_text())['commands']
    link=commands[-1]
    cmds=[]
    for name in ['op_helper.c','pmp.c']:
        src=out/name
        if name=='op_helper.c':
            orig=MODEL/name
            cmd,=[cmd for cmd in commands[:-1] if str(orig) in cmd]
            obj=str(orig)+'.o'
            file=str(orig)
            shutil.copy(orig,src)
            edit(src,[('void helper_tlb_flush(CPURISCVState *env)', '''extern unsigned int batch_writes;
void helper_tlb_flush(CPURISCVState *env)'''),
                ('        tlb_flush(cs);\n    }\n}\n\nvoid helper_tlb_flush_all','''        tlb_flush(cs);
        if (env->priv == PRV_M && batch_writes) {
            qemu_log_mask(LOG_GUEST_ERROR, "BANK %u", batch_writes);
            for (int i = 0; i < 16; i++) {
                unsigned cfg = env->pmp_state.pmp[i].cfg_reg;
                qemu_log_mask(LOG_GUEST_ERROR, " %u:%lx", cfg,
                              cfg ? env->pmp_state.pmp[i].addr_reg : 0UL);
            }
            qemu_log_mask(LOG_GUEST_ERROR, "\\n");
            batch_writes = 0;
        }
    }
}

void helper_tlb_flush_all''')])
        else:
            import shlex
            entry,=[x for x in json.loads((TREE/'compile_commands.json').read_text())
                    if x['file'].endswith('target/riscv/pmp.c') and x['output'] in link]
            file,obj=entry['file'],entry['output']
            shutil.copy(TREE/file,src)
            cmd=shlex.split(entry['command'])+['-I'+str((TREE/file).resolve().parent)]
            edit(src,[('void pmpcfg_csr_write(', 'unsigned int batch_writes;\nvoid pmpcfg_csr_write('),
                      ('    trace_pmpcfg_csr_write(', '    batch_writes++;\n    trace_pmpcfg_csr_write(')])
        new=str(src)+'.o'
        link[link.index(obj)]=new
        repl={file:str(src),obj:new,obj+'.d':new+'.d'}
        cmds.append([repl.get(x,x) for x in cmd])
    link[link.index('-o')+1]=str(out/'qemu')
    put(out/'commands.json',cmds+[link])
    for cmd in cmds+[link]:
        sp.run(cmd,cwd=TREE,check=True)

def verify_layout(path,fast):
    # Startup includes the initial firmware bank. Compare all later domain switches.
    rows=[l.split()[1:] for l in (path/'qemu.log').read_text().splitlines() if l.startswith('BANK ')]
    counts=Counter()
    for n,*bank in rows:
        checks.require(len(bank)==16,'incomplete snapshot')
        if int(n) in ([3,4] if fast else [24,25]):
            counts[tuple(bank)]+=1
    checks.require(len(counts)==2 and min(counts.values())>=100,'domain coverage')
    return counts

def main(out):
    run=out/'checks'
    run.mkdir()
    observer(run)
    fw=c.profile(out/'model','hardened')['images']['firmware']
    layouts=[]
    for group in ['original','batch','standard']:
        model=run/group
        dest=model/'hardened'
        dest.mkdir(parents=True)
        m=c.profile(MODEL,'hardened')
        if group!='original':
            m['images']['firmware']=fw
        if group!='standard':
            m['images']['qemu']=dict(path=str((run/'qemu').relative_to(ROOT)),sha256=sha(run/'qemu'))
        put(dest/'manifest.json',m)
        shutil.copy(MODEL/'hardened/nanhu.dtb',dest/'nanhu.dtb')
        tests={'E1-routing':(c.routing,100)}
        if group=='standard':
            tests.update({'E3-sequence':(c.sequences,), 'E4-integrity':(c.integrity,0),
                          'E5-state-machine':(c.multisource,), 'E10-stability':(c.routing,10000,False,True)})
        for label,args in tests.items():
            path=model/label/'00'
            c.capture(model,path,'hardened',*args)
            r=json.loads((path/'raw.json').read_text())
            checks.require('error' not in r,r.get('error'))
            checks.boot(path,r)
            if label=='E1-routing':
                checks.permissions(model,[path])
                if group!='standard':
                    layouts.append(verify_layout(path,group=='batch'))
    checks.require(layouts[0].keys()==layouts[1].keys(),'PMP layout mismatch')
    put(run/'layouts.json',[dict(banks=[dict(bank=b,n=n) for b,n in l.items()]) for l in layouts])
    m=c.profile(integrity.MODEL,'hardened')
    m['images']['firmware']=fw
    os.sched_setaffinity(0,{integrity.CPUS[2]})
    meta=dict(model=m,order=integrity.design())
    put(run/'crypto.json',meta)
    integrity.boot(run,0,m,meta['order'][0])
    trials,events=audit.secure(run/'00',0,meta)
    checks.require(all(t['coverage']=='PASS' for t in trials),'crypto coverage')
    put(run/'verified.json',dict(trials=trials,events=len(events),layouts=[list(x.values()) for x in layouts]))

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
