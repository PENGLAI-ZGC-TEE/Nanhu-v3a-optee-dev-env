"""Replay both experiments and export tables, diagnostics and paired plot."""
import csv
import json
import hashlib
import subprocess
import numpy as np
from . import audit as a
from . import integrity as it
from .load import OUT, DOSES, SLOTS, SEED, plan, ROOT

DEST = OUT.parent/'report'
ALGS = ['SHA256','AES-CBC']


def write(name,rows):
    with (DEST/(name+'.csv')).open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def flags(x):
    q1,q3=np.percentile(x,[25,75])
    return (x<q1-1.5*(q3-q1)) | (x>q3+1.5*(q3-q1))


def analyze(rows):
    rng=np.random.default_rng(SEED)
    indices=rng.integers(12,size=(10000,12))
    pairs=[]
    summary=[]
    for alg in ALGS:
        def select(d):
            g=[x for x in rows if x['algorithm']==alg and x['pulses']==d]
            a.require([r['block'] for r in g]==list(range(12)),'pairing')
            return g
        base=select(0)
        for d in DOSES:
            group=select(d)
            x=np.array([r['xtest_us'] for r in group])
            delta=np.array([100*(r['xtest_us']/z['xtest_us']-1) for r,z in zip(group,base)])
            abnormal=flags(delta)
            for i,(r,z) in enumerate(zip(group,base)):
                pairs.append(dict(**r,zero_us=z['xtest_us'],pct=delta[i],flag=int(abnormal[i]),
                    clean_shift_us=r['clean_median_us']-z['clean_median_us'],
                    syscall_shift_us=r['syscall_us']-z['syscall_us']))
            lo,hi=np.percentile(np.median(delta[indices],axis=1),[2.5,97.5])
            loo=[np.median(np.delete(delta,i)) for i in range(12)]
            summary.append(dict(algorithm=alg,dose=d,us=np.median(x),pct=np.median(delta),
                            lo=lo,hi=hi,negative=int(sum(delta<0)),outliers=int(sum(abnormal)),
                            sensitivity=np.median(delta[~abnormal]),loo_min=min(loo),loo_max=max(loo)))
    return summary,pairs


def load():
    m=a.read_plan(OUT)
    a.require(m['slots']==SLOTS and m['seed']==SEED and
              m['order']==json.loads(json.dumps([list(plan(i,'hardened')) for i in range(12)]))
              and m['doses']==json.loads(json.dumps(DOSES)),'load design')
    trials=[]; events=[]; commands=[]
    prev=0
    for i in range(12):
        t,p,o,start,end=a.replay(OUT/f'{i:02}-hardened',m)
        a.require(prev<=start<end,'parallel runs')
        prev=end
        for position,row in enumerate(t):
            def match(v):
                return all(row[k]==v[k] for k in ['arm','algorithm'])
            pulses=list(filter(match,p))
            ops=list(filter(match,o))
            clean=[v['command_us'] for v in ops if all(v['command_end']<=e['t0'] or
                   e['t6']<v['command_start'] for e in pulses)]
            row.update(position=position,clean_median_us=np.median(clean),clean_n=len(clean),
                       irq_sum_us=sum(e['total_us'] for e in pulses))
        trials.extend(t); events.extend(p); commands.extend(o)
    summary,pairs=analyze(trials)
    write('load_pairs',pairs)
    write('load_summary',summary)
    write('load_events',events)
    write('commands',commands)
    return summary,pairs,events


def integrity():
    m=a.read_plan(it.OUT)
    a.require(m['order']==json.loads(json.dumps(it.design())) and m['targets']==it.TARGETS,'order')
    info=json.loads((it.MODEL/'compile.json').read_text())
    source=it.MODEL/'optee/core/pta'
    a.require(a.sha(source/'nanhu_irq_security.c')==info['source'] and
              a.sha(source/'workload.h')==info['header'],'PTA source')
    a.require(info['reference']==hashlib.sha256(bytes(1024)).hexdigest() and
        info['aes']==subprocess.check_output(['openssl','enc','-aes-128-cbc','-nopad','-nosalt',
            '-K','0'*32,'-iv','0'*32],input=bytes(1024)).hex(),'references')
    trials=[]; events=[]
    for i in range(12):
        t,p=a.secure(it.OUT/f'{i:02}',i,m)
        trials.extend(t);events.extend(p)
    write('integrity_trials',trials)
    write('integrity_events',events)
    return trials,events


def plot(summary,pairs):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(11,4.6),sharey=True,layout='constrained')
    for ax,alg,col in zip(axes,ALGS,['#006f80','#8b4915']):
        s=[r for r in summary if r['algorithm']==alg]
        for j,d in enumerate(DOSES):
            ys=[r['pct'] for r in pairs if r['algorithm']==alg and r['pulses']==d]
            ax.scatter(j+np.linspace(-.12,.12,12),ys,color=col,s=12,alpha=.42,edgecolors='none')
        ax.axhline(0,color='#636363',lw=.8)
        ax.errorbar(range(6),[r['pct'] for r in s],
            yerr=[[r['pct']-r['lo'] for r in s],[r['hi']-r['pct'] for r in s]],
            color=col,marker='o',capsize=4,lw=1.6,label='Paired median and 95% bootstrap CI')
        ax.set_xticks(range(6),labels=list(DOSES))
        ax.set_title(alg+'   /   1 KiB')
        ax.set_xlabel('IRQ45 events per 200 commands')
        ax.grid(axis='y',alpha=.18)
        ax.legend(frameon=False,loc='upper right',fontsize=9)
    axes[0].set_ylabel('Change in xtest mean latency (%)')
    fig.suptitle('Nanhu QEMU    |    Each dot represents one paired boot',fontsize=13)
    for ext in ['pdf','png']:
        fig.savefig(DEST/('load.'+ext),dpi=175)
    plt.close(fig)


def main():
    DEST.mkdir(exist_ok=True)
    summary,pairs,events=load()
    trials,irq=integrity()
    plot(summary,pairs)
    lines=['# 南湖安全中断补充实验','',
        '单 hart QEMU，两项实验各 12 次独立启动。[实验方法、判据与异常分析](../../../docs/irqbench.md)。',
        '', '## 可信计算完整性','',
        '表中“同次”要求陷入和返回都位于同一次提供程序调用内。混合组交替触发两个源。每种实际注入的源在每个有中断的批次都必须至少满足一次同次覆盖。','',
        '|算法|组别|运算数|错误|IRQ44 同次/总数|IRQ45 同次/总数|覆盖达标批次|均摊 µs|',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for alg in ALGS:
        for arm in it.ARMS:
            g=[r for r in trials if r['arm']==arm and r['algorithm']==alg]
            def total(k):
                return sum(x[k] for x in g)
            cells=[alg,arm,total('computations'),total('errors')]
            for num in ['44','45']:
                count=total('irq'+num)
                cells.append(f"{total('inside'+num)}/{count}" if count else '—')
            cells.extend([str(sum(x['coverage']=='PASS' for x in g))+'/12' if arm!='zero' else '对照',
                          f"{np.median([x['elapsed_us']/2048 for x in g]):.2f}"])
            lines.append('|'+'|'.join(map(str,cells))+'|')
    lines.extend(['',f"共 {len(irq)} 次中断，{sum(e['same_call'] for e in irq)} 次在同一调用内陷入并返回。全部批次均核对操作结果、路由、中断计数与返回状态。均摊时间含结果检查。",
        '','[各批次](integrity_trials.csv) · [逐中断](integrity_events.csv)','',
        '## 加固镜像下 xtest 的中断负载','',
        '每档 200 次 1 KiB 调用。时延为 12 个启动均值的中位数。相对变化先在启动内相对零中断配对，再取中位数。主比较为 48 次对零次，其他比较为探索性。','',
        '|业务|IRQ45|时延 µs|变化 % [95% CI]|负值对数|异常对数|排除异常后 %|逐一留出范围 %|',
        '|---|---:|---:|---:|---:|---:|---:|---:|'])
    for r in summary:
        lines.append('|{algorithm}|{dose}|{us:.2f}|{pct:+.2f} [{lo:+.2f}, {hi:+.2f}]|{negative}|{outliers}|{sensitivity:+.2f}|{loo_min:+.2f} 至 {loo_max:+.2f}|'.format(**r))
    lines.extend(['','![配对变化和每次启动的散点](load.png)','',
        f"共 {len(events)} 次中断，{sum(x['ctx']==0 for x in events)} 次由 M 上下文领取。设备脉冲落在密码系统调用内 {sum(x['t0_region']=='syscall' for x in events)} 次，实际陷入落在其中 {sum(x['t1_region']=='syscall' for x in events)} 次。",
        '', '[负载汇总](load_summary.csv) · [逐对数据](load_pairs.csv) · [逐中断](load_events.csv) · [命令窗口](commands.csv) · [矢量图](load.pdf)',
        '', '## 异常配对明细','',
        '按同算法同档的四分位距规则标注，全部保留。末列为与任一中断 T0 至 T6 区间均不重叠的命令时延中位数相对本启动零中断组的差，用于检查同一批内其他命令是否也受影响。','',
        '|启动|业务|IRQ45|基线 µs|本组 µs|变化 %|未重叠命令差 µs|','|---|---|---:|---:|---:|---:|---:|'])
    for r in pairs:
        if r['flag']:
            lines.append('|{block:02}|{algorithm}|{arm}|{zero_us:.2f}|{xtest_us:.2f}|{pct:+.2f}|{clean_shift_us:+.2f}|'.format(**r))
    (DEST/'report.md').write_text('\n'.join(lines)+'\n')
    a.require(all(t['coverage']=='PASS' for t in trials),'insufficient overlap')
    print('Verified',len(trials),'PTA batches and',len(pairs),'xtest batches')


if __name__=='__main__':
    main()
