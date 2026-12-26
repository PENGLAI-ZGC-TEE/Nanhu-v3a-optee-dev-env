"""Isolated instrumentation builds. Requires existing security manifests and QEMU ninja tree."""
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT/'build/irq-security'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def put(p, x):
    p.write_text(json.dumps(x, indent=2, ensure_ascii=False)+'\n')


def edit(p, changes):
    s = p.read_text()
    for key, replacement in changes:
        if s.count(key) != 1:
            raise ValueError((p, key))
        s = s.replace(key, replacement)
    p.write_text(s)


def qemu(out):
    build = ROOT/'build/qemu'
    entries = json.loads((build/'compile_commands.json').read_text())
    link = shlex.split(sp.check_output(['ninja','-t','commands','qemu-system-riscv64'],
                                      cwd=build, text=True).splitlines()[-1])
    changes = {
        'bosc_nanhu.c': [('s->pulse_count++;', '''s->pulse_count++;
            qatomic_set(&paper_pulse, paper_clock());''')],
        'cpu_helper.c': [('if (!async) {\n        /* set tval', '''if (async) {
        paper_trap(env, cause);
    }
    if (!async) {
        /* set tval''')],
        'sifive_plic.c': [
            ('plic->irq_track[addrid].irq_id = max_irq;', '''plic->irq_track[addrid].irq_id = max_irq;
                if (addrid < 2 && (max_irq == 44 || max_irq == 45)) {
                    SampleV2 *p = &paper_sample[addrid];
                    p->t2 = paper_clock();
                    p->irq = max_irq;
                    p->ws = plic_world_state(plic, addrid);
                    p->sec = plic_sec_src(plic, max_irq);
                    p->phase = 2;
                }'''),
            ('sifive_plic_set_claimed(plic, value, false);', '''sifive_plic_set_claimed(plic, value, false);
                    if (addrid < 2 && paper_sample[addrid].phase == 2 &&
                        paper_sample[addrid].irq == irq) {
                        paper_sample[addrid].t5 = paper_clock();
                        paper_sample[addrid].phase = 3;
                    }''')],
        'op_helper.c': []}
    cmds = []
    for name, patch in changes.items():
        entry = next(x for x in entries if x['file'].endswith('/'+name)
                     and ('riscv/' in x['file'] or name == 'sifive_plic.c'))
        src = out/name
        obj = str(src)+'.o'
        code = (build/entry['file']).read_text()
        if name == 'op_helper.c':
            a,b,c = code.split('    return retpc;')
            code = a+'    paper_return(env, retpc, 1);\n    return retpc;'+b+'    paper_return(env, retpc, 0);\n    return retpc;'+c
        if name == 'bosc_nanhu.c':
            code += '\nSampleV2 paper_sample[2];\nuint64_t paper_pulse;\n'
        src.write_text(code)
        edit(src, patch)
        replace = {entry['file']:str(src),entry['output']:obj,entry['output']+'.d':obj+'.d'}
        cmd = [replace.get(x,x) for x in shlex.split(entry['command'])]
        cmd += ['-I'+str((build/entry['file']).parent), '-include','qemu/osdep.h',
                '-include',str(HERE/'observer.h')]
        cmds.append(cmd)
        sp.run(cmd, cwd=build, check=True)
        if entry['output'] not in link:
            raise RuntimeError(entry['output'])
        link[link.index(entry['output'])] = obj
    link[link.index('qemu-system-riscv64')] = str(out/'qemu')
    put(out/'commands.json',dict(commands=cmds+[link],objects={x:sha(build/x) for x in link
        if x.endswith(('.a','.o')) and (build/x).is_file()}))
    sp.run(link, cwd=build, check=True)


def tee(out):
    src = out/'optee'
    shutil.copytree(ROOT/'optee_os', src, symlinks=True, ignore=shutil.ignore_patterns('.git'))
    shutil.copytree(ROOT/'config/plat-nanhu',src/'core/arch/riscv/plat-nanhu')
    shutil.copy(HERE/'workload.h',src/'core/pta/')
    edit(src/'core/pta/nanhu_irq_security.c',[
        ('static bool workload_active;', '''static bool workload_active;
#include "workload.h"'''),
        ('status.ns_interrupts++;','{ status.ns_interrupts++; paper_v2[5]++; }'),
        ('status.last_handler_tick = read_time();','''status.last_handler_tick = read_time();
    paper_v2[1] = status.last_handler_tick;
    paper_v2[3] = seq;'''),
        ('status.unexpected_events++;','''status.unexpected_events++;
        paper_v2[2] = read_time();
        paper_v2[4]++;'''),
        ('status.events++;','''status.events++;
    paper_v2[2] = read_time();
    paper_v2[4]++;'''),
        ('count = p[0].value.a;', '''if (paper_prepare())
        return TEE_ERROR_GENERIC;
    count = p[0].value.a;'''),
        ('workload_active = true;', 'workload_active = true; paper_v2[10] = 1;'),
        ('iterations += 1024;', 'iterations += 1024; paper_crypto();'),
        ('workload_active = false;', 'workload_active = false; paper_v2[10] = 0;')])
    edit(src/'core/arch/riscv/plat-nanhu/main.c',[
        ('nanhu_irq_security_handle();','nanhu_irq_security_handle();\n\treturn ITRR_HANDLED;')])
    edit(src/'core/drivers/plic.c',[('return !plic_nanhu_quiet &&','return id != 44 && id != 45 && !plic_nanhu_quiet &&')])
    sp.run(['make','-C',src,'O='+str(out/'tee-build'),'-j12','ARCH=riscv','PLATFORM=nanhu',
            'CFG_NANHU_IRQ_SECURITY_TEST=y','CROSS_COMPILE=riscv64-linux-gnu-'],check=True)
    elf = out/'tee-build/core/tee.elf'
    syms = sp.check_output(['riscv64-linux-gnu-nm',elf],text=True)
    return int(next(x.split()[0] for x in syms.splitlines() if x.endswith(' paper_v2')),16)


def build(out):
    out.mkdir(parents=True)
    qemu(out)
    addr = tee(out)
    # External initrd overlays the slow DHCP setup on this networkless board.
    overlay = out/'overlay'
    (overlay/'etc/network').mkdir(parents=True)
    (overlay/'etc/network/interfaces').write_text('auto lo\niface lo inet loopback\n')
    initrd = out/'overlay.cpio'
    with initrd.open('wb') as f:
        sp.run(['cpio','-o','-H','newc','--owner=0:0'],cwd=overlay,
               input=b'etc/network/interfaces\n',stdout=f,check=True)
    for group in ('hardened','baseline'):
        orig = BASE/('security-'+group)
        profile = json.loads((orig/'manifest.json').read_text())
        for item in profile['images'].values():
            if sha(ROOT/item['path']) != item['sha256']:
                raise RuntimeError(item)
        dest = out/group
        dest.mkdir()
        dts = dest/'nanhu.dts'
        shutil.copy(orig/'nanhu.dts',dts)
        edit(dts,[('chosen {',f'''chosen {{
            linux,initrd-start = <0x0 0x89000000>;
            linux,initrd-end = <0x0 {hex(0x89000000+initrd.stat().st_size)}>;'''),
                  ('riscv,secure-irqs = <41 43 45>;','riscv,secure-irqs = <41 43 45>;\n nanhu,secure-irq-quiet;')])
        dtb = dts.with_suffix('.dtb')
        sp.run(['dtc','-I','dts','-O','dtb','-o',dtb,dts],check=True)
        args = ['make','opensbi-jump','NPROC=12',f'dtb_file={dtb}',f'opensbi_builddir={dest}/sbi']
        if group == 'baseline':
            args.append('platform-cflags-y=-DNANHU_SECURITY_BASELINE_TEST_ONLY')
        sp.run(args,cwd=ROOT,check=True)
        profile.pop('canary_address',None)
        profile['snapshot'] = addr
        for k,p in dict(qemu=out/'qemu',tee=out/'tee-build/core/tee.bin',dtb=dtb,
                        firmware=dest/'sbi/platform/generic/firmware/fw_jump.bin',overlay=initrd).items():
            profile['images'][k] = dict(path=str(p.relative_to(ROOT)),sha256=sha(p))
        put(dest/'manifest.json',profile)


if __name__ == '__main__':
    build(Path(sys.argv[1]).resolve())
