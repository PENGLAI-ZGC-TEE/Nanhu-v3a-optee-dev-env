"""Single-hart diagnostic QEMU. Existing E7.3 firmware, PLIC and guest are unchanged."""
from pathlib import Path
import json, shlex, subprocess
from paper_v2.build import edit, put, sha, ROOT

OUT=ROOT/'build/pmpcost'
MODEL=ROOT/'build/paper-security-v2/model01'
TREE=ROOT/'build/qemu'
CODE=r'''
#include "qemu/timer.h"
static uint64_t t0, t16, flush_ns, cfg, addr, cf, af;
static FILE *pf;
static inline uint64_t ptick(void) { return qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL); }
void pmpbench_end(void);
void pmpbench_end(void)
{
    if (!t0) return;
    uint64_t end = ptick();
    if (!pf) {
        pf=fopen(getenv("PMP_LOG"),"wx");
        assert(pf);
        setvbuf(pf, NULL, _IOFBF, 4096);
    }
    fprintf(pf,"%lu,%lu,%lu,%lu,%lu,%lu,%lu,%lu\n",t0,t16,end,cfg,addr,cf,af,flush_ns);
    if (addr && (end >> 20) != (t0 >> 20)) fflush(pf);
    t0=t16=flush_ns=cfg=addr=cf=af=0;
}
'''
def build(out):
    out.mkdir(parents=True)
    link=json.loads((MODEL/'commands.json').read_text())['commands'][-1]
    entries=json.loads((TREE/'compile_commands.json').read_text())
    cmds=[]
    for name in ['pmp','op_helper']:
        e,=[e for e in entries if e['file'].endswith('target/riscv/'+name+'.c')]
        
        original=(TREE/e['file']).resolve()
        if name=='op_helper':
            cmd,=[c for c in json.loads((MODEL/'commands.json').read_text())['commands'][:-1] if str(MODEL/'op_helper.c') in c]
            e=dict(output=str(MODEL/'op_helper.c.o'),file=str(MODEL/'op_helper.c'),command=shlex.join(cmd))
        src=out/original.name
        src.write_text((TREE/e['file']).read_text())
        if name=='pmp':
            edit(src,[('#include "qemu/osdep.h"','#include "qemu/osdep.h"\n'+CODE),
                ('    trace_pmpcfg_csr_write(', '    cfg++;\n    trace_pmpcfg_csr_write('),
                ('    trace_pmpaddr_csr_write(', '    addr++;\n    trace_pmpaddr_csr_write('),
                ('    int i;\n    target_ulong cfg_val = 0;', '''    if (!t0) t0=ptick();
    if (cfg==16 && addr==0 && !t16) t16=ptick();
    int i;
    target_ulong cfg_val = 0;''')])
            chunks=src.read_text().split('tlb_flush(env_cpu(env));')
            assert len(chunks)==4
            for i,k in enumerate(['cf','af']):
                chunks[i]+='{ uint64_t before=ptick(); tlb_flush(env_cpu(env)); flush_ns+=ptick()-before; '+k+'++; }'
            src.write_text(''.join(chunks[:3])+'tlb_flush(env_cpu(env));'+chunks[3])
        else:
            edit(src,[('void helper_tlb_flush(CPURISCVState *env)','extern void pmpbench_end(void);\nvoid helper_tlb_flush(CPURISCVState *env)'),
                      ('        tlb_flush(cs);\n    }\n}\n\nvoid helper_tlb_flush_all','        tlb_flush(cs);\n        if (env->priv == PRV_M) pmpbench_end();\n    }\n}\n\nvoid helper_tlb_flush_all')])
        obj=e['output']
        new=str(out/(name+'.o'))
        link[link.index(obj)]=new
        repl={obj:new,obj+'.d':new+'.d',e['file']:str(src)}
        cmds.append([repl.get(x,x) for x in shlex.split(e['command'])]+['-I'+str(original.parent)])
    link[link.index('-o')+1]=str(out/'qemu')
    cmds.append(link)
    put(out/'commands.json',cmds)
    for cmd in cmds:
        subprocess.run(cmd,cwd=TREE,check=True)
    put(out/'hash.json',{p.name:sha(p) for p in [out/'qemu',out/'pmp.c',out/'op_helper.c']})

if __name__=='__main__':
    build(OUT/'q1')
