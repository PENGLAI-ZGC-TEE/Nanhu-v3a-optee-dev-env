"""Fail closed on missing observations. No guest access is needed for replay."""
import json
import re
import struct
import subprocess

from .build import ROOT
from .collect import FIELDS, STATUS, BENCH, STORE

SEQS=[1,1,3,65536,0,2,3,4,65535,5,6,7,8]
STAGES=['response','claim','dispatch','handler','to_complete','return']
RANGES=[('secure_trigger',0x30003000,12),('plic_security',0x3c010000,14),
        ('plic_m_enable',0x3c002000,7),('plic_m_context',0x3c200000,12)]
NAMES=['E1-routing','E3-sequence','E4-integrity','E5-state-machine',
       'E8-latency','E9-xtest','E9-storage','E9-sizes','E10-stability','calibration']


def require(condition,msg):
    if not condition:
        raise ValueError(msg)


def route(x,w,irq):
    require((x['irq'],x['ws'],x['sec'],x['ctx'])==
            (irq,w,int(irq==45),int(w==1 or irq==44)), 'routing')
    require(x['gpr']==0 and all(x[k]==1 for k in ['pc','privilege','satp','sie']),
            'return context')
    times=[x['t'+str(i)] for i in range(7) if i not in (3,4) or irq==45]
    require(times[0]>0 and times==sorted(times),'clock ordering')
    if irq==45:
        require(x['last']==x['sequence'],'wrong sequence in handler')


def sequence(rows):
    require([x['sequence'] for x in rows]==SEQS,'sequence coverage')
    good=bad=last=0
    for i,x in enumerate(rows):
        n=x['sequence']
        route(x,0,45)
        if n==last+1 and 1<=n<=65535:
            good+=1
            last=n
        else:
            bad+=1
        s=x['state']
        require(x['last_word']==2*n+1 and x['handled']==i+1 and
                (s['events'],s['unexpected_events'],s['last_sequence'])==(good,bad,last),
                'sequence acknowledgment')


def state_machine(r,qtest):
    rows=r['raw']
    a,b,ws,thr,p43,p45=r['eligible']
    require(a&b&0x2800==0x2800 and ws==0 and min(p43,p45)>thr,'source eligibility')
    require(r['saved']==r['restored'] and r['initial']==r['final'],'state restoration')
    expected=[('idle',None,0,0),('claim45',45,183,0),('pending43',None,183,2048),
              ('busy',0,183,2048),('release45',None,182,2048),
              ('claim43',43,175,0),('release43',None,174,0)]
    for x,(name,claim,track,pending) in zip(rows,expected,strict=True):
        require(x['step']==name and x['claim']==claim and x['track']==track and
                x['pending']&0x2800==pending and not (x['other']&1 and x['other']>>2==43),
                'state machine '+name)
    for address,key in [('3c012000','track'),('3c012004','other'),('3c001004','pending'),
                        ('3c200004','claim')]:
        values=re.findall(r'readl 0x'+address+r'\n\[S [^\n]+ OK (0x[0-9a-f]+)',qtest)
        require([int(v,16) for v in values]==[x[key] for x in rows if x[key] is not None],
                'qtest '+key)


def integrity(rows):
    require(sorted(t['rate'] for t in rows)==[0,10,50,100],'missing rate')
    for t in rows:
        a,b,s=t['before'],t['after'],t['status']
        require(b[6]>a[6] and b[5]-a[5]==len(t['events'])==t['rate'] and
                not any(b[7:11]) and not s['workload_errors'] and not s['memory_errors'],
                'integrity or delivery')
        for x in t['events']:
            route(x,1,44)
            require(s['workload_start_tick']<=x['t0']<=x['t6']<=s['workload_end_tick'],
                    'outside workload')


def perf_rows(name,tag,rows,serial):
    batch,arm=tag.split('-')
    result=[]
    def record(test,us,mib=None):
        result.append(dict(test=test,boot=int(batch),arm=arm,us=us,mib_s=mib))
    def crypto(test,text):
        means=re.findall(r'mean=([\d.]+)us .*?\(([\d.]+)MiB/s\)',text)
        require(len(means)==1,'benchmark summary '+test)
        record(test,*map(float,means[0]))
    sizes=name=='E9-sizes'
    if sizes:
        require(sorted((t['algorithm'],t['size']) for t in rows)==
                [(a,b) for a in ('AES-CBC','SHA256') for b in (64,256,1024,4096)],'sizes')
        chunks=serial.split('Starting test: ')[1:]
        require(len(chunks)==16,'warm-up pairs')
    else:
        require(sorted(t['case'] for t in rows)==list(BENCH if name=='E9-xtest' else STORE),'cases')
    for i,row in enumerate(rows):
        n=(3 if sizes else 20) if arm=='B2' else 0
        require(row['rc']==0 and len(row['pulses'])==n and
                row['after']['events']-row['before']['events']==n,'benchmark delivery')
        if sizes:
            alg,size=row['algorithm'],row['size']
            for j,loops in enumerate([20,200]):
                text=chunks[2*i+j]
                require(text.startswith('CBC, encrypt, keysize=128' if alg=='AES-CBC' else 'SHA256,')
                        and f'size={size} bytes' in text and f'loops={loops}, warm-up=0' in text,'size banner')
            crypto(f'{alg}-{size}',text)
        else:
            test='benchmark_'+str(row['case'])
            block=serial.split('* '+test+' ',1)[1].split('__SEC_RC__',1)[0]
            require(test+' OK' in block and '1 test case of which 0 failed' in block,test)
            if row['case'] in STORE:
                vals=re.findall(r'test data size: (\d+),.*?delta: (\d+)\(ms\)',block,re.S)
                require(len(vals)==8 and len(set(k for k,v in vals))==8,'storage sizes')
                for k,v in vals:
                    record(test+'-'+k,int(v)*1000)
            else:
                crypto(test,block)
    return result


def boot(path,r):
    name=path.parent.name
    rows=r['raw']
    qemu=(path/'qemu.log').read_text()
    qt=(path/'qtest.log').read_text()
    serial=(path/'serial.log').read_text()
    first,final=r['initial'],r['final']
    states=[json.loads(v) for v in re.findall(STATUS,serial)]
    require(states[0]==first and states[-1]==final and first['events']==first['last_sequence']==0
            and all(s['digest']==first['digest'] and not s['memory_errors'] and
                    not s['workload_errors'] for s in states),'serial integrity')
    require(r['snapshot'][0]==2 and 'Kernel panic' not in serial and
            'hwirq=45' not in serial,'startup or Linux ownership')
    if name=='E5-state-machine':
        state_machine(r,qt)
        return []
    pv=[dict(zip(FIELDS,map(int,s.split()),strict=True))
        for s in re.findall(r'^PV2 (.+)$',qemu,re.M)]
    pulses=[(int(a,16),int(b,16)) for a,b in
            re.findall(r'writel (0x3000[23]000) (0x[0-9a-f]+)',qt)]
    if name=='calibration':
        require(len(rows)==final['events']==220 and all(a<=b<=c for a,b,c in rows),'calibration')
        require(pulses==[(0x30003000,n*2+1) for n in range(1,221)],'calibration pulse')
        if path.name.endswith('-1'):
            require(len(pv)==220 and all(b<=x['t0']<=x['t1']<=x['t2']<=c
                    for (a,b,c),x in zip(rows,pv)), 'clock calibration')
        else:
            require(not pv,'control has instrumentation')
        return []
    if name.startswith('E9'):
        require(all((x['irq'],x['ctx'],x['ws'],x['sec'],x['gpr'],x['pc'],x['privilege'],
                     x['satp'],x['sie'])==(45,0,0,1,0,1,1,1,1) for x in pv),'business path')
        n=sum(len(t['pulses']) for t in rows)
        require(len(pv)==final['events']==n and final['unexpected_events']==0 and
                pulses==[(0x30003000,i*2+1) for i in range(1,n+1)],'business pulses')
        return perf_rows(name,path.name,rows,serial)
    events=[x for t in rows for x in t['events']] if name=='E4-integrity' else rows
    require(pv==[{k:x[k] for k in FIELDS} for x in events],'qemu return log')
    expected=[(0x30003000,2*x['sequence']+1) if x['irq']==45 else
              (0x30002000,3) for x in events]
    require(pulses==expected,'qtest stimuli')
    pairs=re.findall(r'plic-tee (claim|complete): ctx=(\d+) hart=0 mode=. irq=(4[45]) sec=(\d) ws=(\d)',qemu)
    require(pairs==[(op,str(x['ctx']),str(x['irq']),str(x['sec']),str(x['ws']))
                    for x in events for op in ['claim','complete']],'claim/complete matching')
    if name=='E4-integrity':
        require(states[1:-1]==[x['status'] for x in rows],'workload status')
        integrity(rows)
        return []
    words=re.findall(r'read 0x[\da-f]+ 32\n\[S [^\n]+ OK 0x([\da-f]+)',qt)
    require([struct.unpack('<4Q',bytes.fromhex(w)) for w in words]==
            [(x['t3'],x['t4'],x['last'],x['handled']) for x in rows if x['irq']==45],
            'trusted snapshots')
    if name=='E3-sequence':
        sequence(rows)
        require([x['state'] for x in rows]==states[1:-1],'serial sequence')
        return []
    n={'E1-routing':100,'E8-latency':220,'E10-stability':10000}[name]
    worlds=[0] if n==10000 else [0,1]
    irqs=[45,44] if n==100 else [45]
    require([(x['world'],x['source'],x['index']) for x in rows]==
            [(w,i,j) for w in worlds for i in irqs for j in range(n)],'coverage')
    seq=0
    for x in rows:
        route(x,x['world'],x['source'])
        if x['irq']==45:
            seq+=1
            require(x['sequence']==x['handled']==seq,'secure counts')
        elif x['world']:
            require(x['dropped']==x['index']+1,'foreign irq disposition')
    require(seq==final['last_sequence']==final['events'] and not final['unexpected_events']
            and not any(r['post'][7:11]),'post state')
    if n!=10000:
        require(r['workload']==states[1] and r['post'][6]>0 and
                all(final['workload_start_tick']<=x['t0']<=x['t6']<=final['workload_end_tick']
                    for x in rows if x['world']),'trusted execution window')
    if n==100:
        require(serial.count('[ree-plic] claim cpu=0 hwirq=44')==n and
                serial.count('[ree-plic] eoi cpu=0 hwirq=44')==n,'Linux IRQ44')
    if n==10000:
        require(r['checks']==states[1:-1] and
                [s['events'] for s in r['checks']]==list(range(100,10001,100)),'checkpoints')
    return []


def permissions(model,boots):
    dtb=model/'hardened/nanhu.dtb'
    def cells(node,prop):
        cmd=['fdtget','-t','x',dtb,'/chosen/opensbi-domains/'+node,prop]
        return [int(v,16) for v in subprocess.check_output(cmd,text=True).split()]
    domains=[]
    for key in ('untrusted-domain','trusted-domain'):
        a=cells(key,'regions')
        domains.append(dict(zip(a[::2],a[1::2])))
    result=[]
    for key,base,order in RANGES:
        ph=cells(key,'phandle')[0]
        require(cells(key,'base')==[0,base] and cells(key,'order')==[order] and
                [d[ph] for d in domains]==[0,63],key+' DTB')
        end=base+(1<<order)-1
        for path in boots:
            pmp=re.findall(r'PV2PMP (\d+) (\d+) (\d+) (\d+)',(path/'qemu.log').read_text())
            entries=[tuple(map(int,v)) for v in pmp]
            hits=[(a,b,cfg) for _,a,b,cfg in entries if cfg&24 and b>=base and a<=end]
            require(len(entries)==16 and hits[0]==(base,end,24),'PMP '+key)
            require(re.search(fr'Domain2 Region\d+ +: 0x{base:016x}-0x{end:016x} .*S/U: \(\)',
                              (path/'serial.log').read_text()),'domain '+key)
        result.append(dict(region=key,start=hex(base),end=hex(end),pmp_samples=len(boots),
                           historical={0x30003000:'A3',0x3c010000:'A4/A5',0x3c002000:'A6'}.get(base,'-')))
    for i in range(3,7):
        def read(group):
            return json.loads((ROOT/f'build/evidence/examples/{group}/A{i}/result.json').read_text())
        b,h=read('baseline'),read('hardened')
        require(b['probe']['error']==0 and b['result']=='PASS' and h['probe']['error']==-14
                and h['before']==h['after'] and h['result']=='PASS','historical A'+str(i))
    return result
