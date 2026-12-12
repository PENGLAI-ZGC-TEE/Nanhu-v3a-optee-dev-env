#!/usr/bin/python3
"""Run real guest commands, retaining complete serial output and exit codes."""
import argparse, datetime, hashlib, json, os, platform, subprocess
from pathlib import Path
import pexpect

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--out', type=Path, required=True)
p.add_argument('--samples', type=int, default=128)
p.add_argument('--repeats', type=int, default=5)
p.add_argument('--sizes', default='0,64,256,1024')
p.add_argument('--smoke', action='store_true')
p.add_argument('--boundary', action='store_true')
p.add_argument('--icount', action='store_true')
a = p.parse_args()
if not 1 <= a.samples <= 256 or a.repeats < 1:
 p.error('samples must be 1..256; repeats must be positive')
if a.smoke and a.boundary:
 p.error('select smoke or boundary, not both')
if a.out.exists() and any(a.out.iterdir()):
 p.error('output directory must be empty to preserve previous evidence')
a.out.mkdir(parents=True, exist_ok=True)
images = {'qemu': ROOT/'build/qemu/qemu-system-riscv64',
          'firmware': ROOT/'build/opensbi-demo/platform/generic/firmware/fw_jump.bin',
          'tee': ROOT/'build/optee_os/core/tee.bin',
          'linux': ROOT/'build/linux/arch/riscv/boot/Image',
          'dtb': ROOT/'build/secure_irq_demo/nanhu-bench.dtb'}
cmd = [str(images['qemu']), '-machine', 'bosc-nanhu', '-cpu', 'bosc-nanhu',
       '-smp', '1', '-m', '8G', '-bios', str(images['firmware']),
       '-device', f"loader,file={images['tee']},addr=0x81000000",
       '-device', f"loader,file={images['linux']},addr=0x82000000", '-nographic']
if a.icount: cmd += ['-icount', 'shift=0,align=off,sleep=off']
if a.smoke: cmd += ['-d', 'guest_errors', '-D', str(a.out/'qemu.log')]
meta = {'started':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'command':cmd, 'host':platform.platform(), 'samples':a.samples,
        'repeats':a.repeats, 'sizes':a.sizes, 'smoke':a.smoke, 'boundary':a.boundary,
        'timebase_hz':10000000, 'measurement_clock':'QEMU guest rdtime',
        'icount':a.icount, 'runs':[],
        'artifacts':{k:{'path':str(v.relative_to(ROOT)),
                        'sha256':hashlib.sha256(v.read_bytes()).hexdigest()}
                     for k,v in images.items()}}
for name in ['opensbi','optee_os','linux','qemu']:
 meta[name+'_revision']=subprocess.check_output(['git','-C',str(ROOT/name),'rev-parse','HEAD'],text=True).strip()
tracked = ['config/nanhu-v3a.dts', 'config/plat-nanhu/main.c',
 'opensbi/lib/utils/irqchip/fdt_irqchip_plic.c', 'opensbi/lib/utils/mpxy/fdt_mpxy_opteed.c',
 'optee_os/core/arch/riscv/kernel/thread_optee_abi_rv.S', 'optee_os/core/drivers/plic.c',
 'optee_os/core/pta/nanhu_irq_demo.c', 'optee_os/lib/libutee/include/pta_nanhu_irq_demo.h',
 'host/nanhu_irq_demo/nanhu_irq_demo.c', 'scripts/run_secure_irq_demos.py']
meta['source_sha256'] = {f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in tracked}
serial = (a.out/'serial.log').open('w')
c = pexpect.spawn(cmd[0],cmd[1:],cwd=str(ROOT),encoding='utf-8',codec_errors='replace',timeout=120,maxread=65536)
c.logfile_read=serial
try:
 c.expect('buildroot login:');c.sendline('root');c.expect(r'# ')
 c.sendline('stty -echo');c.expect(r'# ')
 cmds=[]
 if a.smoke:
  cmds=[('smoke','nanhu_irq_demo ree 8 64'),('smoke','nanhu_irq_demo tee 8 64'),
        ('regression','nanhu_irq_test ree-trigger-ns44'),
        ('regression','nanhu_irq_test ree-trigger-sec45'),
        ('regression','nanhu_irq_test trigger-sec'),
        ('regression','nanhu_irq_test trigger-ns')]
 elif a.boundary:
  cmds = [('boundary', f'nanhu_irq_demo {mode} {n} {size}')
          for mode in ['ree','tee'] for n,size in [(1,0),(256,1024)]]
  cmds += [('invalid', 'nanhu_irq_demo ree 257 64; test $? -eq 2'),
           ('invalid', 'nanhu_irq_demo tee 8 1025; test $? -eq 2'),
           ('invalid', 'nanhu_irq_demo tee 0 0; test $? -eq 1')]
 else:
  for rep in range(a.repeats):
   for size in map(int,a.sizes.split(',')):
    # Alternate order across repetitions to reduce run-order bias.
    for mode in (['ree','tee'] if rep%2==0 else ['tee','ree']):
     cmds.append((f'r{rep:02}_{mode}_{size}',f'nanhu_irq_demo {mode} {a.samples} {size}'))
 for ident,command in cmds:
  marker=f'__DONE_{len(meta["runs"])}__'
  serial.write(f'\nHOST_RUN {ident} {command}\n');serial.flush()
  c.sendline(command+'; echo '+marker+'$?')
  c.expect(marker+r'(\d+)')
  rc=int(c.match.group(1));output=c.before
  meta['runs'].append({'id':ident,'command':command,'exit_code':rc})
  (a.out/f'{len(meta["runs"]):02}_{ident}.log').write_text(output)
  print(ident,'exit',rc,flush=True)
  c.expect(r'# ')
  if rc: raise RuntimeError(f'Guest failed: {command} exit={rc}')
 meta['result']='PASS'
except Exception as exc:
 meta['result']='FAIL';meta['error']=str(exc)
 raise
finally:
 meta['finished']=datetime.datetime.now(datetime.timezone.utc).isoformat()
 (a.out/'manifest.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n')
 c.close(force=True);serial.close()
