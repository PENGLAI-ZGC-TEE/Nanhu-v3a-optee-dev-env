"""Check E2 evidence after shutting down the virtual machines."""
import csv
import json
import re
import sys
from pathlib import Path

def check(path):
    obj=json.loads((path/'result.json').read_text())
    serial=(path/'serial.log').read_text(errors='replace')
    log=(path/'qemu.log').read_text()
    busy=path.name.endswith('-busy')
    secure='-B-' not in path.name
    assert obj['staged']==busy and obj['result']=='PASS'
    assert 'Kernel panic' not in serial and 'Oops -' not in serial
    lines=re.findall(r'E2CTX (rd=-?\d+ [^\r\n]*complete=-?\d+)',serial)
    assert lines and len(set(lines))==1
    p={k:int(v) for k,v in re.findall(r'(\w+)=(-?\d+)',lines[0])}
    assert p==obj['access']
    assert obj['before']==obj['after']
    assert obj['threshold_before']==obj['threshold_after']
    assert all(p[k]==(-14 if secure else 0) for k in ['rd','wr','verify','claim','complete'])
    if secure:
        domain=re.search(r'Domain(\d+) Name\s+: untrusted-domain',serial)[1]
        assert re.search(r'Domain'+domain+r' Region\d+\s+: 0x0*3c200000-0x0*3c200fff .*S/U: \(\)',serial)
        assert obj['threshold_before']==0
        if busy:
            assert obj['fixture_claim']==45 and obj['track_before']==obj['track_after']==183
            assert not obj['track_released']&1
        else:
            assert not obj['track_after']&1
        recovered=obj['recovery']
        assert recovered['events']==obj['before']['events']+1==1
        assert recovered['last_sequence']==1 and recovered['last_handler_tick']>0
        assert not any(recovered[k] for k in ('unexpected_events','memory_errors','workload_errors'))
        ops=re.findall(r'^plic-tee (claim|complete): ctx=0 hart=0 mode=M irq=45 sec=1 ws=0',log,re.M)
        assert ops==['claim','complete']*(1+busy)
        pv=[list(map(int,x.split()[1:])) for x in log.splitlines() if x.startswith('PV2 45 ')]
        assert len(pv)==1+busy and pv[-1][:4]==[45,0,0,1]
        assert pv[-1][4]>0 and pv[-1][-5:]==[0,1,1,1,1]
    else:
        assert p['initial']==obj['threshold_before']==7 and p['readback']==1
        assert p['restore']==0 and p['id']==0
    return dict(boot=path.name,threshold_before=obj['threshold_before'],threshold_after=obj['threshold_after'],
                **{k:p[k] for k in ('rd','wr','verify','claim','complete')},
                **{k:obj.get(k,'') for k in ('track_before','track_after','track_released')},
                recovery=obj.get('recovery',{}).get('events',''),result='PASS')

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    d=Path(sys.argv[1])
    rows=[]
    for folder,arms in [('e2',['B-idle','S-idle','S-busy']),('e2old',['hardened-idle','hardened-busy'])]:
        for i in range(4):
            for arm in arms:
                rows.append(check(d/folder/f'{i:02}-{arm}'))
    with (d/'e2.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    print(len(rows),'boots PASS')
