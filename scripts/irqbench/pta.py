import hashlib
import shutil
import subprocess as sp

from e9.model import ROOT, DEFAULT, edit, profile, put, sha



def build_secure(out,base=DEFAULT):
    m=profile(base,'hardened')
    out.mkdir(parents=True)
    src=out/'optee'
    shutil.copytree(base/'optee',src,symlinks=True)
    pta=src/'core/pta/nanhu_irq_security.c'
    code=pta.read_text()
    digest=hashlib.sha256(bytes(1024)).digest()
    aes=sp.check_output(['openssl','enc','-aes-128-cbc','-nopad','-nosalt','-K','0'*32,
                         '-iv','0'*32],input=bytes(1024))
    assert len(aes)==1024
    header=(ROOT/'scripts/irqbench/trial.h').read_text().replace('SHA_REFERENCE',','.join(map(str,digest))).replace('AES_REFERENCE',','.join(map(str,aes)))
    edit(pta.parent/'workload.h',[('TEE_ALG_AES_ECB_NOPAD','TEE_ALG_AES_CBC_NOPAD')])
    # Retain the workload's native interrupt policy. Change only the payload.
    code=code.replace('#include "workload.h"','#include "workload.h"\n'+header)
    def splice(text, start, end, body):
        i=text.index(start)
        j=text.index(end,i)
        return text[:i]+body+text[j:]
    code=splice(code,'uint64_t value = 7','if (cmd == IRQ_SECURITY_STATUS)','\n\t')
    code=splice(code,'for (i = 0; i < 16; i++)','old = thread_mask_exceptions', '''for (i = 0; i < 20; i++)
        if (!trial(0, status.workloads % 2))
            return TEE_ERROR_GENERIC;
    sha_windows[0][0] = 0;
    sha_windows[0][1] = 0;
    ''')
    code=splice(code,'deadline = status.workload_start_tick','thread_mask_exceptions(THREAD_EXCP_ALL);','''thread_unmask_exceptions((old | THREAD_EXCP_FOREIGN_INTR) &
                             ~THREAD_EXCP_NATIVE_INTR);
    for (i = 1; i <= TRIALS; i++) {
        if (!trial(i, status.workloads % 2))
            status.workload_errors++;
        sha_windows[0][0] = i;
    }
    ''')
    code=splice(code,'/* Independent affine','status.digest = check();','')
    code=code.replace("plic_enable_current_irq(45);","plic_enable_current_irq(44); plic_enable_current_irq(45);")
    pta.write_text(code)
    target=out/'tee-build'
    cmd=['make','-C',str(src),'O='+str(target),'-j12','ARCH=riscv','PLATFORM=nanhu',
         'CFG_NANHU_IRQ_SECURITY_TEST=y','CROSS_COMPILE=riscv64-linux-gnu-']
    put(out/'compile.json',dict(command=cmd,source=sha(pta),reference=digest.hex(),aes=aes.hex(),header=sha(pta.parent/"workload.h")))
    with (out/'build.log').open('w') as log:
        sp.run(cmd,check=True,stdout=log,stderr=sp.STDOUT)
    syms=sp.check_output(['riscv64-linux-gnu-nm',target/'core/tee.elf'],text=True)
    for key,name in [('trace','sha_windows'),('snapshot','paper_v2')]:
        m[key]=int(next(s.split()[0] for s in syms.splitlines() if s.endswith(' '+name)),16)
    image=target/'core/tee.bin'
    m['images']['tee']=dict(path=str(image.relative_to(ROOT)),sha256=sha(image))
    (out/'hardened').mkdir()
    put(out/'hardened/manifest.json',m)



MODEL = ROOT/'build/irqbench/model01'
if __name__=='__main__':
    build_secure(MODEL)
