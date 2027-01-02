"""Bound direct vCPU run-queue wait using whole-command schedstat deltas."""
import argparse
from pathlib import Path
from statistics import median
from .standard_report import require, read, table
from .standard_plot import values
from .standard import DOSES,N


def analyze(out):
    trials=values(out/'trials.csv')
    raw={}
    timed=[]
    for r in trials:
        i,g,j=int(r['boot']),r['arm'],int(r['position'])
        if (i,g) not in raw:
            raw[i,g]=read(out/f'{i:02}-{g}'/'raw.json')['trials']
        t=raw[i,g][j]
        require((float(r['us']),r['case'],int(r['dose']))==
                (t['us'],t['case'],t['dose']),'trial identity')
        cpu,wait,slices=t['sched_delta']
        require(min(cpu,wait,slices)>=0,'schedstat counters')
        timed.append(dict(boot=i,arm=g,case=t['case'],position=j,dose=t['dose'],us=t['us'],
                    cpu_ms=cpu/1e6,wait_ms=wait/1e6,slices=slices,
                    wait_pct=100*wait/(1000*N*t['us'])))
    require(len(timed)==792,'incomplete')
    table(out/'vcpu_wait.csv',timed)
    lines=['# 宿主机 vCPU 调度等待核查','',
        '从 QEMU vCPU 线程的 /proc 调度统计取每条 xtest 命令前后的差值。等待比例为整条命令在运行队列中的等待时间除以 5000 × xtest mean。分子包含预热等额外阶段，只用于估计直接调度等待可解释的量级，不能直接从结果中扣除。','',
        '|系统与注入次数|批数|等待中位数（ms）|等待比例中位数（%）|最大等待比例（%）|',
        '|---|---:|---:|---:|---:|']
    for g in 'BS':
        for d in (DOSES if g=='S' else [0]):
            rows=[r for r in timed if (r['arm'],r['dose'])==(g,d)]
            vals=[r['wait_pct'] for r in rows]
            ms=median(r['wait_ms'] for r in rows)
            lines.append(f'|{g} {d}|{len(rows)}|{ms:.3f}|{median(vals):.3f}|{max(vals):.3f}|')
    lines+=['','## 单对变化的量级比较','',
      '若把整个命令的排队等待都计入正式耗时，参照减去等待后的最小估算值为三批扣减值的中位数。对于负差，若实测对照耗时仍低于该值，则单靠参照 vCPU 已记录的直接排队等待不足以解释差值。这个检查假设宿主机等待与来宾时间一比一对应，不涉及 CPU 频率、共享缓存、I/O 线程或来宾内部调度，不能据此确定因果。','',
      '|比较|负差数|直接等待不足以解释的负差数|','|---|---:|---:|']
    pairs=values(out/'pairs.csv')
    for d in DOSES:
        g,key=('S','IRQ'+str(d)) if d else ('B','S')
        n=m=0
        for x in pairs:
            if float(x[key])>=float(x[g]):
                continue
            n+=1
            z=[r for r in timed if (r['boot'],r['arm'],r['case'],r['dose'])==(int(x['boot']),g,x['case'],0)]
            require(len(z)==3,'reference')
            m+=float(x[key])<median(r['us']-1000*r['wait_ms']/N for r in z)
        label='D'+str(d) if d else 'B2'
        lines.append(f'|{label}|{n}|{m}|')
    (out/'vcpu_wait.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    analyze(p.parse_args().out)
