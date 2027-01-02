"""Keep the existing E7.3 suite unchanged, supplying a measured CPU placement."""
import os,json,sys,time,csv
from pathlib import Path
from newbench import unified_waves as waves, standard as s, unified as u
from newbench.wave_host import read,busy
d=Path(sys.argv[1]).resolve()
plan=json.loads((d/'cores.json').read_text())
pins=plan['pins']
monitor=plan['monitor']
cpus=[i for group in pins for i in group]+[monitor]
sib=plan['sibling']
assert len(set(cpus+[sib[str(i)] for i in cpus]))==38
os.sched_setaffinity(0,{monitor})
out=d/'e73'
if sys.argv[2]=='sample':
    with (out/'host.csv').open('x') as f:
        w=csv.writer(f)
        w.writerow(['time','vcpu','mhz_snapshot','cpu_busy_pct','sibling_busy_pct','io_busy_pct','driver_busy_pct','load1','io_sibling','driver_sibling'])
        a=read()
        while len(list(out.glob('??-?/raw.json')))<24:
            time.sleep(1)
            b=read()
            now=time.time()
            for io,v,dr in pins:
                mhz=int(Path(f'/sys/devices/system/cpu/cpu{v}/cpufreq/scaling_cur_freq').read_text())/1000
                w.writerow([now,v,mhz,*[busy(a,b,i) for i in (v,sib[str(v)],io,dr)],os.getloadavg()[0],busy(a,b,sib[str(io)]),busy(a,b,sib[str(dr)])])
            f.flush()
            a=b
else:
    s.PINS=[tuple(x) for x in pins]*2
    old=json.loads((s.ROOT/'build/retest1231/e73/plan.json').read_text())
    old['pins']=list(pins)*2
    assert old==u.plan()
    waves.run(out,sys.argv[2]=='replay')
