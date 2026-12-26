"""Isolated demo client initrd for the existing hardened Nanhu paper image."""
from pathlib import Path
import json
import shutil
import subprocess as sp
from paper_v2.build import ROOT, sha, put, edit
from paper_v2.collect import profile

BASE = ROOT/'build/paper-run/build'
V2 = ROOT/'build/paper-security-v2/model01'
OUT = ROOT/'build/showcase/model'
CLIENT = ROOT/'host/nanhu_irq_demo/credential_show.c'


def build():
    m = profile(V2,'hardened')
    paper = json.loads((BASE/'manifest.json').read_text())
    for name in ['linux','tee']:
        image = BASE/'images'/name
        if sha(image) != paper['images'][name]['sha256']:
            raise ValueError(name)
        m['images'][name] = dict(path=str(image.relative_to(ROOT)),sha256=sha(image))
    m.pop('snapshot',None)
    out = OUT
    out.mkdir(parents=True)
    overlay = out/'overlay'
    shutil.copytree(V2/'overlay',overlay)
    (overlay/'usr/bin').mkdir(parents=True,exist_ok=True)
    lib = BASE/'rootfs/usr/lib'
    with (out/'build.log').open('w') as log:
        def run(args,**kwargs):
            sp.run(args,check=True,stderr=log,**kwargs)
        run(['riscv64-linux-gnu-gcc','-O2','-Wall','-Wextra','-Werror','-Ihost/nanhu_irq_test',
             '-Ioptee_os/lib/libutee/include',CLIENT,'-L'+str(lib),'-Wl,-rpath-link,'+str(lib),
             '-lteec','-o',overlay/'usr/bin/credential_show'],cwd=ROOT)
        initrd = out/'overlay.cpio'
        with initrd.open('wb') as f:
            run(['cpio','-o','-H','newc','--owner=0:0'],cwd=overlay,stdout=f,
                input=b'etc/network/interfaces\nusr/bin/credential_show\n')
        dts = out/'nanhu.dts'
        shutil.copy(V2/'hardened/nanhu.dts',dts)
        edit(dts,[(hex(0x89000000+(V2/'overlay.cpio').stat().st_size),
                   hex(0x89000000+initrd.stat().st_size))])
        dtb = out/'nanhu.dtb'
        run(['dtc','-I','dts','-O','dtb','-o',dtb,dts])
        run(['make','opensbi-jump','NPROC=8',f'dtb_file={dtb}',f'opensbi_builddir={out}/sbi'],
            cwd=ROOT,stdout=log)
    for k,p in dict(dtb=dtb,overlay=initrd,firmware=out/'sbi/platform/generic/firmware/fw_jump.bin').items():
        m['images'][k]=dict(path=str(p.relative_to(ROOT)),sha256=sha(p))
    m['client']=sha(CLIENT)
    (out/'hardened').mkdir()
    put(out/'hardened/manifest.json',m)


if __name__=='__main__':
    build()
