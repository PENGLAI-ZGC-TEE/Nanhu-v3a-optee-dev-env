from pathlib import Path
from collections import Counter
import json,shlex,subprocess as sp,os
from paper_v2.build import ROOT,sha,put,edit
from paper_v2.collect import profile
from e9.collect import Trace
R=Path(__file__).resolve().parent
D=R/'probe';D.mkdir(exist_ok=True)
os.sched_setaffinity(0,{53,54,55})
tree=ROOT/'build/qemu'
entries=json.loads((tree/'compile_commands.json').read_text())
objs={}
for name in ['op_helper.c','pmp.c']:
 e,=[e for e in entries if e['file'].endswith('/target/riscv/'+name) and e['output'] in json.loads((R.parent/'e7pmp/orig/commands.json').read_text())[1]]
 src=D/name
 src.write_text((tree/e['file']).read_text())
 if name=='pmp.c':
  edit(src,[('void pmpcfg_csr_write(', 'unsigned int cfgwrites, addrwrites;\nvoid pmpcfg_csr_write('),('    trace_pmpcfg_csr_write(', '    cfgwrites++;\n    trace_pmpcfg_csr_write('),('    trace_pmpaddr_csr_write(', '    addrwrites++;\n    trace_pmpaddr_csr_write(')])
 else:
  edit(src,[('void helper_tlb_flush(CPURISCVState *env)','extern unsigned int cfgwrites, addrwrites;\nvoid helper_tlb_flush(CPURISCVState *env)'),('        tlb_flush(cs);\n    }\n}\n\nvoid helper_tlb_flush_all','''        tlb_flush(cs);
        if (env->priv == PRV_M && cfgwrites) {
            unsigned int used = 0;
            for (int j=0;j<16;j++) {used += !!env->pmp_state.pmp[j].cfg_reg;}
            qemu_log_mask(LOG_GUEST_ERROR, "BATCH %u %u %u\\n",cfgwrites,addrwrites,used);
            cfgwrites=addrwrites=0;
        }
    }
}

void helper_tlb_flush_all''')])
 obj=str(src)+'.o'
 objs[e['output']]=obj
 rep={e['file']:str(src),e['output']:obj,e['output']+'.d':obj+'.d'}
 cmd=[rep.get(x,x) for x in shlex.split(e['command'])]+['-I'+str((tree/e['file']).resolve().parent)]
 sp.run(cmd+['-include','qemu/osdep.h','-include','qemu/log.h'],cwd=tree,check=True)
for g,model in [('B','orig'),('S','enhanced')]:
 p=D/g;p.mkdir()
 link=[objs.get(x,x) for x in json.loads((R.parent/'e7pmp'/model/'commands.json').read_text())[1]]
 link[link.index('-o')+1]=str(p/'qemu')
 sp.run(link,cwd=tree,check=True)
 m=profile(R/'main',g)
 assert m['images']['firmware']['sha256']==(profile(R.parent/'e7pmp/main','B')['images']['firmware']['sha256'] if g=='B' else sha(R/'fw/platform/generic/firmware/fw_jump.bin'))
 m['images']['qemu']=dict(path=str((p/'qemu').relative_to(ROOT)),sha256=sha(p/'qemu'))
 put(p/'manifest.json',m)
 t=Trace(m,p)
 try:
  t.boot()
  def rows():return [list(map(int,x.split()[1:])) for x in (p/'qemu.log').read_text().splitlines() if x.startswith('BATCH ')]
  t.trial('SHA256',20,0)
  n=len(rows())
  result=t.trial('SHA256',200,0)
  samples=rows()[n:]
  assert result['rc']==0 and not result['after']['events']
  put(p/'sample.json',dict(start=n,rows=samples,cmd=result['cmd']))
  print(g,Counter(map(tuple,samples)),flush=True)
 finally:t.close()
