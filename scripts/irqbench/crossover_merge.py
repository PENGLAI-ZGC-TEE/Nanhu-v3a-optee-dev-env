"""Summarize two fully audited waves. Preserve signs and every planned cell."""
import argparse
from pathlib import Path
from statistics import median
import numpy as np

from . import crossover as c
from .crossover_report import summarize, checks, table, read, require
from .crossover_publish import values, publish


def merge(root,old):
    paired=[]
    trials=[]
    views=[]
    out=root/'combined'
    out.mkdir(exist_ok=True)
    for i in range(2):
        path=root/f'run{i+1:02}'
        publish(path,old)
        views.append(values(path/'summary.csv'))
        for name,dest in [('pairs',paired),('trials',trials)]:
            for r in values(path/f'{name}.csv'):
                dest.append({k:(v if k=='case' else float(v) if k in ('xtest_us','path_pct','pct')
                                else int(v)) for k,v in r.items()})
                dest[-1]['boot']+=c.BOOTS*i
                dest[-1]['wave']=i+1
    require(len(paired)==8640 and len(trials)==864,'incomplete waves')
    blocks,stats=summarize(paired,2)
    trends=checks(blocks,trials,stats,2)
    idx=np.random.default_rng(72603).integers(12,size=(10000,12))
    for r,a,b in zip(stats,*views,strict=True):
        require(r['case']==a['case']==b['case'] and r['dose']==int(a['dose'])==int(b['dose']),'cell')
        r['first']=float(a['pct'])
        r['repeat']=float(b['pct'])
        obs=[x for x in blocks if x['case']==r['case'] and x['dose']==r['dose']]
        require([x['boot'] for x in obs]==list(range(24)),'boot order')
        y=np.array([x['pct'] for x in obs])
        # Preserve dependence between repeated boot positions across waves.
        r['cluster_low'],r['cluster_high']=np.percentile(
            np.median(y[np.hstack([idx,idx+12])],axis=1),[2.5,97.5])
        r['without02']=median(np.delete(y,2))
        r['wave1_without02']=median(np.delete(y[:12],2))
    for name,rows in [('trends',trends),('pairs',paired),('trials',trials),('blocks',blocks),('summary',stats)]:
        table(out/(name+'.csv'),rows)
    publish(out,old)
    lines=['','## 重复性与异常复核','',
           '第一轮初步复核后固定追加一个完整轮次。第二轮改变窗口先后顺序的随机种子，保持全部业务和密度。两轮均保留，部分执行时间重叠。第一轮为原计划，合并结果属于补充分析。合并区间每次在每轮内有放回抽取 12 次启动。考虑到两轮复用宿主核心，还将相同启动编号跨轮成组自举作敏感性检查，编号 02 在第二轮改用备用核心。','']
    if (root/'invalid/02/raw.json').exists():
        lines+=['第一轮编号 02 的 SHA-1 每百次 4 次注入组有 4 次中断越过窗口，整次启动作废。保留原始数据后原序重测全部 36 批，复测期间并发负载有变化。下表另列合并数据去掉该复测启动的估计。','']
    lines+=['|用例|每百次中断数|第一轮 %|第二轮 %|合并 %|去掉首轮 02 %|按启动编号成组的区间 %|',
            '|---|---:|---:|---:|---:|---:|---:|']
    for r in stats:
        lines.append(f"|{r['case']}|{r['dose']//2}|{r['first']:+.3f}|{r['repeat']:+.3f}|{r['pct']:+.3f}|{r['without02']:+.3f}|[{r['cluster_low']:+.3f}, {r['cluster_high']:+.3f}]|")
    with (out/'report.md').open('a') as f:
        f.write('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--old',type=Path)
    args=parser.parse_args()
    merge(args.root,args.old)
