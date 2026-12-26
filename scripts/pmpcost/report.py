"""Replay E7.3 domain measurements. Keep observation and original QEMU runs separate."""
import csv, json, re, sys, struct
from statistics import mean, median
import numpy as np
from .build import OUT, ROOT, sha
from irqcost.analysis import verify_plan, data, clean, require, check_rows, check_qtest
from irqcost.report import paired
from irqcost.zero import COMMANDS, SLOTS

# The original verifier rejects any control after command 200. For the
# separately labelled sensitivity run, still replay the complete transaction
# sequence including late read-only controls after the last command.
def replay_late(tx,trace,t):
    require(t['dose']==0 and all(not x[2] for x in t['slots']),'read-only')
    def counter():
        req,reply=next(tx)
        require(req==['readq',hex(trace)],'trace counter')
        return int(reply[0],16)
    first=counter()
    require(first==t['first'],'initial progress')
    for target,recorded,_ in t['slots']:
        done=counter()-first
        while done<target:
            done=counter()-first
        require(done==recorded and done<=201,'late progress')
        require(next(tx)[0]==['readl','0x30003004'],'unexpected write')
    last=counter()
    require(last==t['last']==first+201,'commits')
    actual=[]
    while first<last:
        req,reply=next(tx)
        require(req[:2]==['read',hex(trace+(first%512+1)*56)],'trace address')
        raw=bytes.fromhex(reply[0][2:])
        require(len(raw)==int(req[2]) and 0<len(raw)<=56*(512-first%512),'trace size')
        actual.extend(list(x) for x in struct.iter_unpack('<7Q',raw))
        first+=len(raw)//56
    require(actual==t['rows'],'trace mismatch')


def save(name,rows):
    with (OUT/(name+'.csv')).open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def pmp_metrics(a,rows,hard):
    # Endpoints are the starts of adjacent formal commands (199 intervals).
    z=np.asarray(rows[1:])[:,:4]*100
    require(a[-1,0]>z[-1,-1] and a[0,0]<z[0,0],'trace length')
    u=a[(a[:,0]>=z[0,0])&(a[:,0]<z[-1,0])]
    start,bound,end,cfg,addr,cf,af,ns=u.T
    slot=np.searchsorted(z[:,0],start,side='right')-1
    inside=start<z[slot,3]
    require(np.all((start<bound)&(bound<end)&(end<=np.where(inside,z[slot,3],z[slot+1,0]))) and
            np.all((ns>=0)&(ns<=end-start)) and np.all(end[:-1]<=start[1:]),'timing')
    n=8 if hard else 4
    require(np.all(cfg==16+addr) and np.all((addr==n)|(addr==n+1)),'PMP CSR count')
    require(np.all(cf==2*n+1) and np.all(af==1),'PMP flush count')
    require(len(u)%2==0 and np.all(addr[::2]==n+1) and np.all(addr[1::2]==n),'direction')
    counts=np.bincount(slot,minlength=199)
    require(len(counts)==199 and np.all(counts>=2) and np.all(counts%2==0),'pairing')
    dt=end-start
    cycle=(z[-1,0]-z[0,0])/199000
    return dict(interval_us=cycle,switches=len(u)/199,extra_intervals=int(sum(counts>2)),
                pmp_us=dt.sum()/199000,disable_us=(bound-start).sum()/199000,
                configure_us=(end-bound).sum()/199000,flush_us=ns.sum()/199000,
                other_us=cycle-dt.sum()/199000,inside_us=dt[inside].sum()/199000,
                outside_us=dt[~inside].sum()/199000,tee_us=dt[addr==n].mean()/1000,
                ree_us=dt[addr==n+1].mean()/1000,nswitch=len(u),cfg_writes=int(sum(cfg)),
                addr_writes=int(sum(addr)),cfg_flush=int(sum(cf)),addr_flush=int(sum(af)))

def replay(name):
    path=OUT/name
    m=verify_plan(path)
    obs=not m['control']
    require(len(m['order'])==(8 if obs else 12) and m['slots']==SLOTS,'plan')
    for k in ('linux','tee','overlay','qemu'):
        require(len({v['images'][k]['sha256'] for v in m['models'].values()})==1,k)
    if obs:
        for file,digest in json.loads((OUT/'q1/hash.json').read_text()).items():
            require(sha(OUT/'q1'/file)==digest,file)
    trials=[]
    prev=0
    for i,(order,first) in enumerate(m['order']):
        for g in order:
            d=path/f'{i:02}-{g}'
            r,log,serial,tx=data(d)
            require(prev<=r['start']<r['end'] and 'PV2 ' not in log,'overlap/irq')
            prev=r['end']
            hard=g=='hardened'
            require(re.search(r'Boot HART PMP Count +: 16',serial),'PMP slots')
            args=json.loads((d/'command.json').read_text())
            require(args[args.index('-bios')+1]==str(ROOT/m['models'][g]['images']['firmware']['path']),'firmware')
            require(args[0]==str(ROOT/m['models'][g]['images']['qemu']['path']),'model')
            serial_means=re.findall(r'mean=([\d.]+)us stddev=',serial)
            require(len(serial_means)==6,'xtest rows')
            require([serial.count(f'Domain{k} Region') for k in (1,2)]==([8,9] if hard else [4,5]),'regions')
            require(len(r['trials'])==6,'trials')
            if obs:
                lines=(d/'pmp.csv').read_text().splitlines(keepends=True)
                a=np.array([list(map(int,l.split(','))) for l in lines if l.endswith('\n')])
            for j,t in enumerate(r['trials']):
                for s in [t['before'],t['after']]:
                    clean(s)
                    require(s['events']==s['ns_interrupts']==0,'events')
                alg=sorted(COMMANDS,key=lambda x:x!=first)[j//3]
                n=200 if j%3 else 20
                require((alg,n,0,0)==(t['algorithm'],t['n'],t['rc'],t['dose']) and
                        [s[0] for s in t['slots']]==(SLOTS if n==200 else []) and
                        all(not s[2] for s in t['slots']),'trial')
                late=any(x[1]>=201 for x in t['slots'])
                (replay_late if late else check_qtest)(tx,m['models'][g]['trace'],t)
                check_rows(t['rows'],alg,n)
                if n==20:continue
                xt,=re.findall(r'mean=([\d.]+)us stddev=',t['output'])
                require(xt==serial_means[j],'serial xtest')
                metrics=pmp_metrics(a,t['rows'],hard) if obs else {}
                trials.append(dict(block=i,group=g,algorithm=alg,rep=j%3,late=int(late),xtest_us=float(xt),
                    command_us=mean((v[3]-v[0])/10 for v in t['rows'][1:]),**metrics))
            require(next(tx,None) is None,'qtest residue')
    save(name+'_trials',trials)
    bad={t['block'] for t in trials if t['late']}
    print('late blocks',bad)
    for mode,blocks in [('strict',sorted(set(range(len(m['order'])))-bad)),('all',range(len(m['order'])))]:
        stats(name,m,trials,mode,blocks)


def stats(name,m,trials,mode,blocks):
    summary=[]
    for alg in COMMANDS:
        for k in [k for k in trials[0] if k.endswith('_us') or k=='switches']:
            values={g:[mean(t[k] for t in trials if t['block']==i and t['group']==g and t['algorithm']==alg)
                       for i in blocks] for g in m['models']}
            pairs=[('baseline','hardened')]
            if m['control']:pairs.extend([('baseline','checks'),('checks','hardened')])
            for l,h in pairs:
                if min(values[l])<=0:continue
                s=dict(algorithm=alg,metric=k,reference=l,test_group=h,**paired(values[l],values[h]))
                summary.append(s)
                print(alg,k,l[0]+h[0],*(round(s[x],2) for x in ['base','test','delta','low_us','high_us','pct','low','high']))
    save(name+'_'+mode,summary)

if __name__=='__main__':
    for name in sys.argv[1:]:replay(name)
