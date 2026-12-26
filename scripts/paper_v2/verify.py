"""A second calculation using the raw logs and Python's standard library."""
import csv
import json
import math
import re
import statistics as st
from pathlib import Path

from .checks import require


def same(a,b):
    require(math.isclose(float(a),float(b),abs_tol=1e-8),f'{a} != {b}')


def independent(out,tabs):
    ana=out/'analysis'
    for key,records in tabs.items():
        with (ana/(key+'.csv')).open() as stream:
            for saved,raw in zip(csv.DictReader(stream),records,strict=True):
                require(set(saved)==set(raw),'columns changed '+key)
                for k,v in raw.items():
                    if isinstance(v,(int,float)):
                        same(saved[k],v)
                    else:
                        require(saved[k]==('' if v is None else v),'changed '+key+' '+k)
    for world in (0,1):
        durations=[]
        for path in sorted((out/'E8-latency').glob('*/qemu.log')):
            ticks=[list(map(int,line.split()[1:])) for line in path.read_text().splitlines()
                   if line.startswith('PV2 45 ') and int(line.split()[3])==world]
            require(len(ticks)==220,'latency coverage')
            durations.extend((x[8]-x[4])/10 for x in ticks[20:])
        row=next(x for x in tabs['latency'] if x['world']==world and x['stage']=='total')
        same(row['median'],st.median(durations))
        same(row['mean'],st.mean(durations))
        cuts=st.quantiles(durations,n=100,method='inclusive')
        same(row['p95'],cuts[94])
        same(row['p99'],cuts[98])
    for path in (out/'E10-stability').glob('*/qtest.log'):
        pulses=[int(x,16) for x in re.findall(r'writel 0x30003000 (0x\w+)',path.read_text())]
        require(pulses==list(range(3,20002,2)),'long-run input sequence')
    for x in tabs['paired']:
        v={(r['boot'],r['arm']):r[x['metric']] for r in tabs['business'] if r['test']==x['test']}
        a,b=x['contrast'].split('/')
        sign=1 if x['metric']=='us' else -1
        same(x['estimate'],st.median(sign*100*(v[i,a]-v[i,b])/v[i,b] for i in range(10)))
    require((out/'report/report.md').stat().st_size>1000,'missing chapter')
    for ext in ('svg','png'):
        require(len(list((out/'report').glob('fig*.'+ext)))==8,'figure count')
