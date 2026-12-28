import subprocess as sp,json,os,time
from paper_v2.collect import Lab,profile,ROOT,put,sha,event
from paper_v2.checks import route
from pathlib import Path
from e9.collect import Trace
R=Path(__file__).resolve().parent
D=R/'ordinary'
P=ROOT/'build/paper-security-v2/model01'
os.sched_setaffinity(0,{25})
for a in ['B','S']:
 d=D/a
 d.mkdir(parents=True)
 s=(R.parent/'e7pmp/orig/sifive_plic.c' if a=='B' else ROOT/'qemu/hw/intc/sifive_plic.c').read_text()
 for token,extra in [('sifive_plic_set_claimed(plic, max_irq, true);','if(max_irq==44){SampleV2 *p=&paper_sample[addrid]; p->irq=44; p->t2=paper_clock(); p->phase=2;}'),('sifive_plic_set_claimed(plic, value, false);','if(value==44){paper_sample[addrid].t5=paper_clock();paper_sample[addrid].phase=3;}')]:
  assert s.count(token)==1
  s=s.replace(token,token+'\n'+extra)
 (d/'sifive_plic.c').write_text(s.replace('qemu_log_mask(LOG_GUEST_ERROR,','qemu_log_mask(0,'))
 commands=json.loads((P/'commands.json').read_text())['commands']
 cc=[x.replace(str(P),str(d)) for x in commands[2]]
 if a=='B':cc.insert(1,'-I'+str(R.parent/'e7pmp/orig'))
 link=[x.replace(str(P),str(d)) if x in [str(P/'qemu'),str(P/'sifive_plic.c.o')] else x for x in commands[-1]]
 for cmd in (cc,link):sp.run(cmd,cwd=ROOT/'build/qemu',check=True)
 m=profile(R/'sizes',a)
 m['images']['qemu']=dict(path=str((d/'qemu').relative_to(ROOT)),sha256=sha(d/'qemu'))
 put(d/'manifest.json',m)
for i in range(8):
 for a in ('BS' if i%2==0 else 'SB'):
  path=D/f'{i:02}-{a}'
  path.mkdir()
  g=Lab(profile(D,a),path)
  r=dict(raw=[])
  try:
   g.boot()
   r['pins']=Trace.pins(g,23,24)
   g.command('echo 1 > /proc/sys/kernel/printk')
   with (path/'qemu.log').open() as log:
    for j in range(110):
     event(g,r,log,0,44,j)
     route(r['raw'][-1],0,44)
     g.snap(1,4)
   r['status']=g.status()
   assert not r['status']['events']
  finally:
   g.close()
   put(path/'raw.json',r)
  print(path.name,'PASS',flush=True)
