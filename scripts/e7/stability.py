"""Supplementary distribution checks. Use all commands; keep xtest as primary."""
from pathlib import Path
import json,csv
from statistics import median,mean
from irqcost.report import paired
from irqcost.analysis import read
import analyze
R=Path(__file__).resolve().parent
D=R/'results'
def rows(base,names):
 result=[]
 for n in names:
  for i in range(12):
   for g in 'BS':
    r=read(base/n/f'{i:02}-{g}'/'raw.json')
    for alg in ('SHA256','AES-CBC'):
     commands=[(v[3]-v[0])/10 for t in r['trials'] if t['n']==200 and t['algorithm']==alg for v in t['rows'][1:]]
     assert len(commands)==800 and min(commands)>0
     commands.sort()
     result.append(dict(run=n,block=i,arm=g,case=alg,avg=mean(commands),p50=median(commands),p95=commands[759],p99=commands[791],maximum=commands[-1]))
 return result
def analyze_set(base,names,prefix):
 v=rows(base,names)
 analyze.write(prefix+'command_distribution',v)
 s=[]
 for name in ('AES-CBC','SHA256'):
  for metric in ('avg','p50','p95','p99'):
   data=[[t[metric] for t in v if t['case']==name and t['arm']==g] for g in 'BS']
   s.append(dict(case=name,metric=metric,**paired(*data)))
 analyze.write(prefix+'command_summary',s)
if __name__=='__main__':
 analyze_set(R,['quiet1','quiet2'],'')
 if (R/'isolated').is_dir():
  analyze.R=R/'isolated'
  analyze.a.DEST=R/'isolated'
  v=analyze.primary('quiet1')
  analyze.a.DEST=D
  analyze.write('isolated_trials',v)
  analyze.contrast('isolated',v,['BS'])
  assert read(R/'quiet1/plan.json')['order']==read(R/'isolated/quiet1/plan.json')['order']
  analyze_set(R/'isolated',['quiet1'],'isolated_')
