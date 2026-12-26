"""Recompute all results from the four independently captured experiments."""
from statistics import mean, median
from collections import defaultdict
import numpy as np
from .analysis import BASE, DEST, ROOT, sha, read, write, require, paths, zero_rows


def paired(a,b):
    a,b=np.array(a),np.array(b)
    require(a.shape==b.shape and len(a)>1 and np.all(a>0),'pairs')
    d=b-a
    pct=d*100/a
    idx=np.random.default_rng(72603).integers(len(a),size=(10000,len(a)))
    def ci(x):
        return np.percentile(np.median(x[idx],axis=1),[2.5,97.5])
    lo,hi=ci(pct)
    l,h=ci(d)
    loo=[median(np.delete(pct,i)) for i in range(len(a))]
    return dict(n=len(a),base=median(a),test=median(b),delta=median(d),low_us=l,high_us=h,
                pct=median(pct),low=lo,high=hi,positive=int(sum(d>0)),loo_min=min(loo),loo_max=max(loo))


def summarize_zero(rows):
    pairs=[]
    stats=[]
    for alg in sorted({r['algorithm'] for r in rows}):
        for metric in ['xtest','command','syscall','outside']:
            samples=[]
            for i in range(12):
                block=[r for r in rows if r['algorithm']==alg and r['block']==i]
                a,b=[mean(r[metric] for r in block if r['group']==g) for g in ('baseline','hardened')]
                samples.append(dict(algorithm=alg,metric=metric,block=i,first=block[0]['first'],
                                    base=a,test=b,delta=b-a,pct=(b-a)*100/a))
            pairs.extend(samples)
            stats.append(dict(algorithm=alg,metric=metric,**paired([s['base'] for s in samples],
                         [s['test'] for s in samples]),**{g+'_first':median(s['pct'] for s in samples
                         if s['first']==g) for g in ('baseline','hardened')}))
    write('zero_pairs',pairs)
    write('zero_summary',stats)
    return stats


def summarize_paths(rows,mode):
    bins=defaultdict(list)
    for r in rows:
        if not r['warmup']:
            key=r['group'][0]+'-'+r['origin']+str(r['irq'])
            bins[key].append(r)
    boots=[]
    stats=[]
    for key,data in sorted(bins.items()):
        subs=[]
        for i in range(8):
            block=[r for r in data if r['block']==i]
            require(len(block)==100,'batch size')
            v=[r['total'] for r in block]
            subs.append(dict(path=key,block=i,p50=median(v),p95=np.percentile(v,95),
                             p99=np.percentile(v,99),maximum=max(v)))
            if mode!='count':
                for metric in ['wait_us','service_us']:
                    subs[-1][metric]=median(r[metric] for r in block)
        boots.extend(subs)
        values=[s['p50'] for s in subs]
        totals=[r['total'] for r in data]
        metrics=['user','supervisor','machine'] if mode=='count' else ['wait_us','service_us']
        stats.append(dict(path=key,boot_p50=median(values),min_boot=min(values),max_boot=max(values),
                          p50=median(totals),p95=np.percentile(totals,95),p99=np.percentile(totals,99),
                          maximum=max(totals),**{m:median(r[m] for r in data) for m in metrics}))
    write(mode+'_boots',boots)
    write(mode+'_summary',stats)
    return boots,stats


def table(data,keys,labels):
    lines=['| '+' | '.join(labels.split())+' |','|'+'---|'*len(labels.split())]
    for row in data:
        lines.append('| '+' | '.join(str(row[k]) if isinstance(row[k],str) else
                     f'{row[k]:.2f}' for k in keys.split())+' |')
    return '\n'.join(lines)


def main():
    for p,d in read(BASE/'counter/hashes.json').items():
        require(sha(ROOT/p)==d,p)
    z,t,c=zero_rows(),paths(False),paths(True)
    DEST.mkdir(exist_ok=True)
    write('zero_trials',z)
    write('time_events',t)
    write('count_events',c)
    zs=summarize_zero(z)
    boots,ts=summarize_paths(t,'time')
    _,cs=summarize_paths(c,'count')
    isolated=paths(False,True)
    write('isolated_events',isolated)
    cold,cs2=summarize_paths(isolated,'isolated')
    coldpair=[dict(metric=k,**paired(*[[r[k] for r in cold if r['path']==key]
              for key in ['h-REE44','h-REE45']])) for k in ['p50','p95','wait_us','service_us']]
    write('isolated_pairs',coldpair)
    comparisons=[]
    for a,b in [('b-REE44','h-REE44'),('h-REE44','h-REE45'),('h-TEE45','h-REE45')]:
        for k in ['p50','p95']:
            comparisons.append(dict(reference=a,target=b,metric=k,**paired(*[
                [s[k] for s in boots if s['path']==key] for key in (a,b)])))
    write('time_pairs',comparisons)
    report=f"""# 南湖 QEMU 单 hart 性能复核

两组共用增强型 PLIC。b 为基线固件配置，h 为加固配置。IRQ44 为普通事件，IRQ45 为安全事件。所有时延单位均为 μs。

## 零注入业务

12 个配对块，每次启动每算法两轮各 200 次，先取两轮均值。各列分别取中位数。区间为配对块重采样 10,000 次的 95% 百分位区间。末两列为依次去掉一个块后的相对变化范围。

{table(zs,'algorithm metric base test delta pct low high loo_min loo_max','算法 区间 基线 加固 配对差 变化% 下限% 上限% 删一最小% 删一最大%')}

command 为 TA 命令计时段，syscall 是其中的密码操作。outside 为 xtest 减 command 的剩余时间，包含未独立计量的软件路径和测量边界差异。各行分位数不可相加。

## T0 到 T6 端到端时延

每条路径 8 次启动，每次剔除预定的 10 次预热，保留 100 次。主指标为各启动 P50 的中位数，其余列在 800 个事件上统计。TEE44 执行丢弃策略。

{table(ts,'path boot_p50 p50 p95 p99 maximum wait_us service_us','路径 主指标 P50 P95 P99 最大 等待P50 处理P50')}

按启动配对，方向为目标减参考。下表的 P95 先在各启动内计算，再做配对，和上表的合并分位数含义不同。

{table(comparisons,'reference target metric delta low_us high_us pct low high','参考 目标 指标 配对差 下限 上限 变化% 下限% 上限%')}

## 独立启动复核

每对在相邻两次启动中各测一种 REE 事件，两种事件返回后均读取同一段 32 字节快照。只使用加固配置。

{table(cs2,'path boot_p50 p50 p95 p99 maximum wait_us service_us','路径 主指标 P50 P95 P99 最大 等待P50 处理P50')}

{table(coldpair,'metric delta low_us high_us pct low high','IRQ45相对IRQ44 配对差 下限 上限 变化% 下限% 上限%')}

## T1 到 T6 客体指令计数

独立插桩运行，分特权级列为合并事件中位数。计数包含异常重执行和调试代码，不代表硬件退休指令或执行周期。

{table(cs,'path boot_p50 user supervisor machine p95 p99 maximum','路径 总数主指标 U S M P95 P99 最大')}

原始日志、预热和极值均保留。详见 [实验说明](../../../docs/irqcost.md)。
"""
    (DEST/'report.md').write_text(report)
    files=[p for d in ['zero01','time01','count01','isolated01','report'] for p in (BASE/d).rglob('*')
           if p.is_file() and p.name!='SHA256SUMS']+[BASE/'counter/hashes.json']
    (DEST/'SHA256SUMS').write_text(''.join(f'{sha(p)}  {p.relative_to(ROOT)}\n' for p in sorted(files)))


if __name__=='__main__':
    main()
