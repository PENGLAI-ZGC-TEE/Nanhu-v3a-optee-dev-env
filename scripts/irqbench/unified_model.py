"""Link identical Nanhu platform/CPU observer objects with the original or secure PLIC."""
import json
from pathlib import Path
import re
import subprocess
from .standard import ROOT, put, sha, profile, require

OUT=ROOT/'build/e73unified/model'
OLD=ROOT/'build/e7pmp/orig'
SRC=ROOT/'build/priority01/model'
MAIN=ROOT/'build/e7priority/main'


def build():
    OUT.mkdir(parents=True)
    commands=json.loads((SRC/'commands.json').read_text())['commands']
    link=commands[-1]
    compiler=next(a for a in commands[:-1] if str(SRC/'sifive_plic.c') in a)
    # Only write enhanced PLIC diagnostics for the two test sources. This
    # prevents unrelated UART/console traffic being logged in S alone.
    code=(SRC/'sifive_plic.c').read_text()
    for event,var in [('plic-mmio claim-read','max_irq'),('plic-tee claim:','max_irq'),
                      ('plic-mmio complete-write','irq'),('plic-tee complete:','irq')]:
        pattern=r'qemu_log_mask\(LOG_GUEST_ERROR,(?=\s*"'+re.escape(event)+')'
        code,num=re.subn(pattern,f'if ({var} == 44 || {var} == 45) qemu_log_mask(LOG_GUEST_ERROR,',code)
        require(num==1,event)
    (OUT/'sifive_plic.c').write_text(code)
    cc=[v.replace(str(SRC/'sifive_plic.c'),str(OUT/'sifive_plic.c')) for v in compiler]
    subprocess.run(cc,cwd=ROOT/'build/qemu',check=True)
    history=[cc]
    for arm,obj in [('B',OLD/'plic.o'),('S',OUT/'sifive_plic.c.o')]:
        dest=OUT/arm
        dest.mkdir()
        cmd=[str(obj) if x==str(SRC/'sifive_plic.c.o') else x for x in link]
        require(cmd.count(str(obj))==1,arm)
        cmd[cmd.index('-o')+1]=str(dest/'qemu')
        subprocess.run(cmd,cwd=ROOT/'build/qemu',check=True)
        history.append(cmd)
        m=profile(MAIN,arm)
        m['images']['qemu']=dict(path=str((dest/'qemu').relative_to(ROOT)),sha256=sha(dest/'qemu'))
        put(dest/'manifest.json',m)
    put(OUT/'link.json',dict(commands=history,inputs={str(p.relative_to(ROOT)):sha(p) for p in
        [OLD/'plic.o',OLD/'sifive_plic.c',SRC/'sifive_plic.c',OUT/'sifive_plic.c',OUT/'sifive_plic.c.o',
         SRC/'op_helper.c.o',SRC/'cpu_helper.c.o',SRC/'bosc_nanhu.c.o']}))


if __name__=='__main__':
    build()
