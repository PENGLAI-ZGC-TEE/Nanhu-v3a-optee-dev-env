"""Concurrent host activity versus QTest windows and signed xtest changes."""
import argparse
import re
from pathlib import Path
from statistics import median
import numpy as np
from .standard_report import read,require,table
from .standard_plot import values
from .standard import DOSES


def aligned(out):
    host=values(out/'host.csv')
    result=[]
    for f in sorted(out.glob('??-?/raw.json')):
        raw=read(f)
        cpu=raw['pins']['vcpu'][0]
        samples=[x for x in host if int(x['vcpu'])==cpu]
        log=(f.parent/'qtest.log').read_text()
        stop=float(re.findall(r'^\[I \+([\d.]+)\] CLOSED',log,re.M)[-1])
        offset=raw['ended']-stop
        times=[float(x)+offset for x in re.findall(r'^\[R \+([\d.]+)\] read 0x[0-9a-f]+ 56$',log,re.M)]
        require(len(times)==len(raw['trials'])*2,'trace windows')
        for j,t in enumerate(raw['trials']):
            start,end=times[2*j:2*j+2]
            require(raw['started']<start<end<raw['ended'],'time alignment')
            row=dict(boot=raw['block'],arm=raw['arm'],vcpu=cpu,case=t['case'],position=j,
                     dose=t['dose'],us=t['us'],start=start,end=end)
            # Assign only sampling intervals fully inside the approximate window.
            h=[b for a,b in zip(samples,samples[1:]) if start<float(a['time'])<float(b['time'])<end]
            row['samples']=len(h)
            for k in ('sibling_busy_pct','cpu_busy_pct','mhz_snapshot','io_busy_pct','driver_busy_pct'):
                row[k]=float(np.mean([float(x[k]) for x in h])) if h else ''
            result.append(row)
    return result


def ranks(vals):
    a=np.asarray(vals)
    return [np.sum(a<x)+.5*np.sum(a==x) for x in a]


def correlate(rows):
    a=[x for x in rows if x['samples']]
    return np.corrcoef(ranks([x['sibling_busy_pct'] for x in a]),ranks([x['relative_pct'] for x in a]))[0,1]


def diagnostics(out):
    data=aligned(out)
    require(len(data)==792,'incomplete run')
    for x in data:
        same=[y['us'] for y in data if all(y[k]==x[k] for k in ('case','arm','dose'))]
        x['relative_pct']=100*(x['us']/median(same)-1)
    table(out/'host_alignment.csv',data)
    z=[x for x in data if x['dose']==0 and x['samples']]
    text=['# 宿主机与测量波动','',
          '每秒读取一次宿主机 CPU 统计。根据 QTest 关闭时间和每批首次及末次轨迹读取估算业务窗口，只取完整落在窗口内的采样间隔。起止存在对齐误差，起初未监测的批次仅缺少诊断数据。全部批次均纳入性能主表。','',
          f'全部 792 批中有 {sum(bool(x["samples"]) for x in data)} 批可对齐，零注入批次为 {len(z)}/432。相对耗时为该批 mean 相对同业务、同系统、同档位全批中位数的变化。零注入批次的相对耗时与同一物理核心另一逻辑 CPU 的忙碌比例的 Spearman 相关系数为 {correlate(z):.3f}。','',
          '|零注入时同核线程忙碌比例|批数|相对耗时中位数|vCPU 频率快照中位数|',
          '|---|---:|---:|---:|']
    for l,r,label in [(0,5,'低于 5%'),(5,20,'5% 至不足 20%'),(20,101,'至少 20%')]:
        a=[x for x in z if l<=x['sibling_busy_pct']<r]
        if a:
            t=median(x['relative_pct'] for x in a)
            m=median(x['mhz_snapshot'] for x in a)
            text.append(f'|{label}|{len(a)}|{t:+.3f}%|{m:.0f} MHz|')
    pairs=[]
    for x in data:
        if not x['dose']:
            continue
        base=[y for y in data if y['arm']=='S' and y['boot']==x['boot'] and y['case']==x['case'] and y['dose']==0]
        require(len(base)==3,'references')
        ref=sorted(base,key=lambda y:y['us'])[1]
        diff=x['sibling_busy_pct']-ref['sibling_busy_pct'] if x['samples'] and ref['samples'] else ''
        pairs.append(dict(boot=x['boot'],case=x['case'],dose=x['dose'],pct=100*(x['us']/ref['us']-1),
                          ref_us=ref['us'],load_us=x['us'],ref_busy=ref['sibling_busy_pct'],
                          load_busy=x['sibling_busy_pct'],busy_delta_pp=diff))
    table(out/'host_pairs.csv',pairs)
    text+=['','同一 S 启动内，按负载批与实际用作零参照的中位批之间的同核忙碌率之差分组。未对齐的配对单列。','',
           '|负载批同核忙碌率相对参照|负差数 / 总数|负差比例|配对变化中位数|','|---|---:|---:|---:|']
    for name,cond in [('低至少 5 个百分点',lambda x:x!='' and x<=-5),
                     ('相差不足 5 个百分点',lambda x:x!='' and abs(x)<5),
                     ('高至少 5 个百分点',lambda x:x!='' and x>=5),('未对齐',lambda x:x=='')]:
        a=[x['pct'] for x in pairs if cond(x['busy_delta_pp'])]
        if a:
            n=sum(v<0 for v in a)
            text.append(f'|{name}|{n}/{len(a)}|{100*n/len(a):.2f}%|{median(a):+.3f}%|')
    text+=['','同核忙碌率为观测变量，未随机分配。此处只检查相关性，不据此筛除样本、扣减耗时或推断上一轮的宿主负载。']
    (out/'host_analysis.md').write_text('\n'.join(text)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    diagnostics(p.parse_args().out)
