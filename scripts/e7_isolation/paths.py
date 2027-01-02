"""E7.2 collection. Use the same timing points, order and prior analysis script."""
import csv,json,os,runpy,shutil,sys,time
from pathlib import Path
from irq_paper_v2 import jobs
from paper_v2 import collect as c,checks
from irqcost import routes,zero
from e9.collect import Trace
from newbench.wave_host import read,busy

root=Path(sys.argv[1]).resolve()
prev=c.ROOT/'build/retest1231/e72'
plan=json.loads((root/'cores.json').read_text())
# Best three physical cores in one node, using their preflight scores only.
cpu,io,driver=[row[1] for row in plan['pins'][:3]]
pins=[io,cpu,driver]
sibs=[plan['sibling'][str(i)] for i in pins]
mon=plan['monitor']
assert len(set(pins+sibs+[mon,plan['sibling'][str(mon)]]))==8
zero.PINS[:]=pins
if sys.argv[2]=='monitor':
    os.sched_setaffinity(0,{mon})
    with (root/'host.csv').open('x') as f:
        w=csv.writer(f)
        w.writerow(['time','io','vcpu','driver','io_sibling','vcpu_sibling','driver_sibling'])
        a=read()
        while not (root/'done').exists():
            time.sleep(1)
            b=read()
            w.writerow([time.time(),*[busy(a,b,i) for i in pins+sibs]])
            f.flush()
            a=b
    sys.exit()

os.sched_setaffinity(0,{driver})
def apply(g,initial):
    info=Trace.pins(g,io,cpu,apply=initial)
    assert info==dict(io=[io],vcpu=[cpu],driver=[driver])
    return info

def bound(fn):
    def collect(g,r,*args):
        r['pins']=apply(g,True)
        r['timed_start']=time.time()
        fn(g,r,*args)
        r['timed_end']=time.time()
        r['last']=apply(g,False)
    return collect

if sys.argv[2]=='collect':
    c.put(root/'pins.json',dict(io=io,vcpu=cpu,driver=driver,siblings=sibs,monitor=mon))
    shutil.copytree(prev/'route',root/'route')
    for arm in 'BS':
        shutil.copytree(prev/'ordinary'/arm,root/'ordinary'/arm)
    shutil.copyfile(prev/'analyze.py',root/'analyze.py')
    for i in range(10):
        for tag,group,args in jobs('E8-latency',i):
            p=root/'E8-latency'/tag
            c.capture(root/'route',p,group,bound(args[0]),*args[1:])
            checks.boot(p,json.loads((p/'raw.json').read_text()))
    routes.MODEL=root/'route'
    routes.COUNT=prev/'counter'
    routes.collect(root/'count01',True,8)
    for i in range(8):
        for arm in ('BS' if i%2==0 else 'SB'):
            p=root/'ordinary'/f'{i:02}-{arm}'
            p.mkdir()
            g=c.Lab(c.profile(root/'ordinary',arm),p)
            r=dict(raw=[])
            try:
                g.boot()
                r['pins']=apply(g,True)
                g.command('echo 1 > /proc/sys/kernel/printk')
                r['timed_start']=time.time()
                with (p/'qemu.log').open() as log:
                    for j in range(110):
                        c.event(g,r,log,0,44,j)
                        checks.route(r['raw'][-1],0,44)
                        g.snap(1,4)
                r['timed_end']=time.time()
                r['last']=apply(g,False)
                r['status']=g.status()
                assert not r['status']['events']
            finally:
                g.close()
                c.put(p/'raw.json',r)
            print(p.name,'PASS',flush=True)
    (root/'done').touch()
assert (root/'analyze.py').read_bytes()==(prev/'analyze.py').read_bytes()
sys.argv=[str(root/'analyze.py'),'boots','ordinary']
runpy.run_path(sys.argv[0],run_name='__main__')
