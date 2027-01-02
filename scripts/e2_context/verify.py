"""E2 M-context conformance test, only in disposable Nanhu QEMU instances."""
import base64, json, re, sys, time
from pathlib import Path
from paper_v2.collect import Lab, ROOT, profile, sha, put

MODEL=ROOT/'build/e73unified/model'
THRESHOLD=0x3c200000
CLAIM=THRESHOLD+4
TRACK=0x3c012000

def run(folder,ko,arm,staged):
    folder.mkdir(parents=True)
    historical=arm=='hardened'
    m=profile(ROOT/'build/paper-security-v2/model01' if historical else MODEL,arm)
    secure=arm in ('S','hardened')
    r=dict(model=m,module=sha(ko),staged=staged,result='FAIL')
    g=Lab(m,folder)
    try:
        g.boot()
        g.command("echo 8 > /proc/sys/kernel/printk")
        # Transfer this fixed test module to the guest RAM filesystem only.
        data=base64.b64encode(ko.read_bytes()).decode()
        for i in range(0,len(data),480):
            g.command("echo "+data[i:i+480]+" >>/tmp/e2.b64")
        g.command("base64 -d /tmp/e2.b64 > /tmp/e2.ko")
        r['before']=g.status()
        r['threshold_before']=g.readl(THRESHOLD)
        if secure:
            assert not g.readl(TRACK)&1
        if staged:
            # Separate device fixture: establish an outstanding 45 under QMP
            # pause, never by an uncontrolled Linux read. Not a CPU IRQ sample.
            g.set_running(False)
            g.inject(45,1)
            r['fixture_claim']=g.readl(CLAIM)
            r['track_before']=g.readl(TRACK)
            assert r['fixture_claim']==45 and r['track_before']==183,r
            g.set_running(True)
        out=g.command('insmod /tmp/e2.ko; dmesg | grep "E2CTX rd="')
        matches=re.findall(r'E2CTX (rd=-?\d+ [^\r\n]*complete=-?\d+)',out)
        assert matches,out
        p=r['access']={k:int(v) for k,v in re.findall(r'(\w+)=(-?\d+)',matches[-1])}
        r['threshold_after']=g.readl(THRESHOLD)
        assert r['threshold_before']==r['threshold_after']
        if secure:
            r['track_after']=g.readl(TRACK)
            assert all(p[x]==-14 for x in ('rd','wr','verify','claim','complete')),p
            if staged:
                assert r['track_after']==183
                g.writel(CLAIM,45)
                r['track_released']=g.readl(TRACK)
                assert not r['track_released']&1
            else:
                assert not r['track_after']&1
        else:
            assert all(p[x]==0 for x in ('rd','wr','verify','restore','claim','complete')),p
            assert p['readback']==1 and p['initial']==r['threshold_before']!=1 and p['id']==0,p
        r['after']=g.status()
        assert r['after']==r['before']
        if secure:
            g.inject(45,1)
            time.sleep(.03)
            r['recovery']=g.status()
            assert r['recovery']['events']==r['before']['events']+1
            assert r['recovery']['last_sequence']==1 and not r['recovery']['unexpected_events']
            assert not g.readl(TRACK)&1
        if secure:
            log=(folder/'qemu.log').read_text()
            for action in ('claim','complete'):
                assert log.count(f'plic-tee {action}: ctx=0 hart=0 mode=M irq=45 sec=1')==1+int(staged)
            events=[line.split() for line in log.splitlines() if line.startswith('PV2 45 ')]
            assert len(events)==1+int(staged) and int(events[-1][5])>0 and events[-1][-4:]==['1']*4
            assert r['threshold_before']==0
        r['result']='PASS'
        print(folder.name,p,r['result'],flush=True)
    finally:
        g.close()
        put(folder/'result.json',r)
if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    root=Path(sys.argv[1]).resolve()
    for i in range(int(sys.argv[2]) if len(sys.argv)>2 else 4):
        cases=[('B',False),('S',False),('S',True)]
        if sys.argv[3:]==['--historical']:
            cases=[('hardened',False),('hardened',True)]
        for arm,stage in cases:
            run(root/f'{i:02}-{arm}-{"busy" if stage else "idle"}',root.parent/'mod/e2_context.ko',arm,stage)
