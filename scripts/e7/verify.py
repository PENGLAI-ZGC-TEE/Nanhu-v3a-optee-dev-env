import timeline
from pathlib import Path
import json,csv
from irqbench import balanced
from paper_v2.build import sha,ROOT
R=Path(__file__).resolve().parent
for name,pins in [('mix',[50,51,52]),('mix2',[50,51,52])]:
 d=R/name
 balanced.PINS=pins
 balanced.configure()
 before={p:sha(p) for p in (d/'report').glob('*.csv')}
 balanced.analyze(d)
 assert before=={p:sha(p) for p in before}
 print(name,'replay OK')
for name in ['E9-storage','E9-sizes','E9-xtest']:
 d=R/name
 assert len(list(d.glob('*/raw.json')))==20
 plan=json.loads((d/'plan.json').read_text())
 for i,(a,b) in enumerate(plan['order']):
  r,s=[json.loads((d/f'{i:02}-{g}/raw.json').read_text()) for g in [a,b]]
  assert r['ended']<=s['started'] and 'error' not in r and 'error' not in s
  assert [x.get('cmd',x.get('case')) for x in r['raw']]==[x.get('cmd',x.get('case')) for x in s['raw']]
 print(name,'order and pairing OK')
for d in ['main','sizes']:
 from paper_v2.collect import profile
 b,s=[profile(R/d,g)['images'] for g in 'BS']
 assert b==profile(R.parent/'e7pmp'/d,'B')['images']
 assert {k for k in b if b[k]['sha256']!=s[k]['sha256']}=={'qemu','firmware','dtb'}
 assert {k for k,v in profile(R.parent/'e7pmp'/d,'S')['images'].items() if v['sha256']!=s[k]['sha256']}=={'firmware'}
 for m in [b,s]:assert (ROOT/m['dtb']['path']).read_bytes() in (ROOT/m['firmware']['path']).read_bytes()
 print(d,'image checks PASS')
from paper_v2 import checks
for p in (R/'regression').glob('*/*/raw.json'):
 checks.boot(p.parent,json.loads(p.read_text()))
 print(p.parent.parent.name,'PASS')
assert len(list((R/'regression').glob('*/*/raw.json')))==4
for g,bank in [('B',[[3,4,4],[3,5,5]]),('S',[[3,8,8],[4,9,9]])]:
 p=R/'probe'/g
 assert profile(R/'probe',g)['images']['firmware']==profile(R/'main',g)['images']['firmware']
 sample=json.loads((p/'sample.json').read_text())
 observed=[list(map(int,x.split()[1:])) for x in (p/'qemu.log').read_text().splitlines() if x.startswith('BATCH ')][sample['start']:]
 assert observed==sample['rows']==bank*(len(observed)//2) and len(observed)>=400
 print(g,'PMP PASS',len(observed)//2,bank)
for d in ['quiet1','quiet2','E9-storage','E9-xtest','E9-sizes']:
 for p in (R/d).glob('*/command.json'):
  cmd=json.loads(p.read_text())
  group=p.parent.name[-1]
  m=profile(R/('main' if d.startswith('quiet') else 'sizes'),group)['images']
  assert '-d' not in cmd and cmd[0]==str(ROOT/m['qemu']['path']) and cmd[cmd.index('-bios')+1]==str(ROOT/m['firmware']['path'])
 print(d,'commands PASS')
for d in ['load','route']:
 assert profile(R/d,'hardened')['images']['firmware']==profile(R/'main','S')['images']['firmware']
