"""Read-only per-second CPU samples. No changes to scheduling policy."""
import time,csv,sys
from pathlib import Path

def read():
    return [list(map(int,r.split()[1:9])) for r in Path('/proc/stat').read_text().splitlines() if r.startswith('cpu')][1:]

def busy(a,b,i):
    d=sum(b[i])-sum(a[i])
    return round(100*(1-(b[i][3]-a[i][3]+b[i][4]-a[i][4])/d),3) if d else ''

if __name__=='__main__':
    out=Path(sys.argv[1])
    with (out/'host.csv').open('x') as f:
        w=csv.writer(f)
        w.writerow(['time','vcpu','mhz_snapshot','cpu_busy_pct','sibling_busy_pct','io_busy_pct','driver_busy_pct','load1'])
        a=read()
        start=time.time()
        while len(list(out.glob('??-?/raw.json')))<24 and time.time()-start<1500:
            time.sleep(1)
            b=read()
            now=time.time()
            load=Path('/proc/loadavg').read_text().split()[0]
            for i in range(2,24,4):
                mhz=int(Path(f'/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq').read_text())/1000
                w.writerow([now,i,mhz,*[busy(a,b,j) for j in (i,i+56,i-1,i+1)],load])
            f.flush()
            a=b
