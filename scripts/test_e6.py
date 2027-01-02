"""Check E6 detection on in-memory copies, without modifying the recorded trace."""
from copy import deepcopy
import json
import sys
from pathlib import Path
from e6 import CSR, verify_event

def check_log(path):
    event=json.loads((path/'raw.json').read_text())['raw'][0]
    sample={}
    for line in (path/'qemu.log').read_text().splitlines():
        if line.startswith('PV2 '):
            break
        if line.startswith('E6'):
            tag,*v=line.split()
            sample[tag]=[int(x,10 if tag in ('E6ARGS','E6PAGE') else 16) for x in v]
    if verify_event(event,sample)['errors']:
        raise ValueError('Expected a valid cross-domain sample')
    tests=[('E6OUT',12+i,key) for i,key in enumerate(CSR)]
    tests += [('E6OUT',1,'domain'),('E6OUT',2,'domain'),('E6MID',7,'ownership'),
              ('E6OUT',7,'ownership'),('E6MID',22,'pmp0'),('E6OUT',23,'PMP_restore'),
              ('E6ARGS',0,'args'),('E6OUT',9,'transaction'),('E6PAGE',0,'message_page')]
    for tag,i,expected in tests:
        s=deepcopy(sample)
        s[tag][i]^=1
        if expected not in verify_event(event,s)['errors'].split(','):
            raise ValueError((tag,i,expected))
    for field in ('pc','gpr','privilege','satp','sie'):
        changed=dict(event)
        changed[field]^=1
        if 'cpu' not in verify_event(changed,sample)['errors']:
            raise ValueError(field)
    print(f'PASS: clean event and {len(tests)+5} altered observations detected')

if __name__=='__main__':
    check_log(Path(sys.argv[1])/'E1-routing/00')
