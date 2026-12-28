from pathlib import Path
import re,sys,json,csv,os
from collections import defaultdict
from statistics import mean,median
from paper_v2 import checks,report as pr
from paper_v2.collect import profile,ROOT,STATUS,FIELDS,sha
from irqcost import analysis as a,report,zero
import numpy as np
R=Path(__file__).resolve().parent
D=R/'results'
D.mkdir(exist_ok=True)
a.BASE=R
a.DEST=D
read=a.read
write=a.write
def boots():
 data=defaultdict(dict)
 for i in range(10):
  p=R/'E8-latency'/f'{i:02}'
  r=read(p/'raw.json')
  checks.boot(p,r)
  data[p.parent.name][p.name]=r
 tabs=pr.results(data,[])
 for key in ['samples','latency']:write(key,tabs[key])
 rows=a.paths(True)
 write('counts',rows)
 report.summarize_paths(rows,'count')
def ordinary():
 out=[]
 for i in range(8):
  for g in 'BS':
   p=R/'ordinary'/f'{i:02}-{g}'
   r=read(p/'raw.json')
   pv=[dict(zip(FIELDS,map(int,s.split()),strict=True)) for s in re.findall('^PV2 (.+)$',(p/'qemu.log').read_text(),re.M)]
   assert len(pv)==len(r['raw'])==110 and not r['status']['events']
   for j,(v,e) in enumerate(zip(pv,r['raw'])):
    checks.route(e,0,44)
    assert all(v[k]==e[k] for k in v)
    if j>=10:out.append(dict(block=i,group=g,total=(v['t6']-v['t0'])/10,service=(v['t6']-v['t1'])/10))
 write('ordinary',out)
 write('ordinary_summary',[dict(metric=k,**report.paired(*[[median(t[k] for t in out if t['block']==i and t['group']==g) for i in range(8)] for g in 'BS'])) for k in ['total','service']])
def primary(name):
 d=R/name
 plan=read(d/'plan.json')
 for f,h in plan['hashes'].items():assert sha(ROOT/f)==h
 for g in 'BS':assert profile(R/'main',g)==plan['models'][g]
 zero.PINS=plan['pins']
 rows=[]
 prev=0
 for i,order in sorted(enumerate(plan['order']),key=lambda x:read(d/f'{x[0]:02}-{x[1][0]}'/'raw.json')['start']):
  assert sorted(order)==list('BS')
  for g in order:
   p=d/f'{i:02}-{g}'
   r,log,serial,tx=a.data(p)
   assert prev<=r['start']<r['end'] and 'PV2 ' not in log
   prev=r['end']
   assert '-d' not in read(p/'command.json')
   assert read(p/'command.json')[0]==str(ROOT/plan['models'][g]['images']['qemu']['path'])
   states=[json.loads(x) for x in re.findall(STATUS,serial)]
   assert states==[s for t in r['trials'] for s in (t['before'],t['after'])]
   for s in states:
    a.clean(s)
    assert s['events']==s['ns_interrupts']==0 and s['digest']==states[0]['digest']
   expected=[(alg,j) for alg in sorted(zero.COMMANDS,key=lambda x:x!=plan['alg'][i][1]) for j in range(5)]
   for (alg,j),t,s in zip(expected,r['trials'],serial.split('Starting test: ')[1:],strict=True):
    n=200 if j else 20
    assert (alg,n,0,0)==(t['algorithm'],t['n'],t['dose'],t['rc'])
    assert s.startswith('SHA256,' if alg=='SHA256' else 'CBC, encrypt, keysize=128') and 'size=1024 bytes' in s and f'inner loops=1, loops={n}, warm-up=0' in s and '__SEC_RC__0' in s
    assert [v[0] for v in t['slots']]==(zero.SLOTS if j else []) and all(v[2]==0 for v in t['slots'])
    a.check_qtest(tx,plan['models'][g]['trace'],t)
    a.check_rows(t['rows'],alg,n)
    us,=re.findall(r'mean=([\d.]+)us stddev=',s)
    if j:rows.append(dict(run=name,block=i,arm=g,test=alg,rep=j,us=float(us)))
   assert next(tx,None) is None
 assert len(rows)==192
 write(name+'_trials',rows)
 return rows
def contrast(name,rows,arms):
 vals=defaultdict(lambda:defaultdict(list))
 for t in rows:vals[t['test']][(t.get('run',''),t['block'],t['arm'])].append(t['us'])
 summary=[]
 for k,d in sorted(vals.items()):
  keys=sorted({v[:2] for v in d})
  for l,h in arms:
   b,s=[[mean(d[x+(g,)]) for x in keys] for g in [l,h]]
   if min(b)>0:res=report.paired(b,s)
   else:res=dict(n=len(b),base=median(b),test=median(s),delta=median(np.subtract(s,b)))
   summary.append(dict(case=k,contrast=h+'/'+l,**res))
 write(name+'_summary',summary)
def business(name):
 d=R/('E9-'+name)
 rows=[]
 for i in range(10):
  for g in 'BS':
   p=d/f'{i:02}-{g}'
   r=read(p/'raw.json')
   assert r['model']==profile(R/'sizes',g)
   for v in checks.boot(p,r):
    rows.append(dict(block=i,**v))
 write(name+'_trials',rows)
 contrast(name,rows,['BS'])
def mix():
 rows=[]
 for name in ['mix','mix2']:
  d=R/name/'report'
  assert len(list(csv.DictReader(open(d/'events.csv'))))==4464
  assert len(list(csv.DictReader(open(d/'trials.csv'))))==288
  rows+=list(csv.DictReader(open(d/'pairs.csv')))
 result=[]
 for alg in ['SHA256','AES-CBC']:
  for dose in [0,3,6,12,24,48]:
   q=[t for t in rows if t['algorithm']==alg and int(t['dose'])==dose]
   assert len(q)==24
   a1=[float(t['zero' if dose else 'first']) for t in q]
   a2=[(float(t['first'])+float(t['second']))/2 if dose else float(t['second']) for t in q]
   result.append(dict(algorithm=alg,dose=dose,**report.paired(a1,a2)))
 write('mix_summary',result)
if __name__=='__main__':
 for name in sys.argv[1:] or ['boots','ordinary','sizes','xtest','storage','mix','quiet1','quiet2','pooled']:
  if name in ['boots','ordinary','mix']:globals()[name]()
  elif name in ['sizes','xtest','storage']:business(name)
  else:contrast(name,primary(name) if name!='pooled' else primary('quiet1')+primary('quiet2'),['BS'])
  print(name,'PASS')
