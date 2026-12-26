"""Post-hoc sensitivity analysis. Never edits measurements or the primary report."""
import csv
from collections import defaultdict
from statistics import median
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'build/showcase/sensitivity'


def read(path):
    with (ROOT/'build'/path).open() as f:
        return list(csv.DictReader(f))


def write(name,rows):
    with (OUT/name).open('w') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def change(new,old):
    return 100*(float(new)/float(old)-1)


def selection(values):
    kept=[v for v in values if v>=0]
    return dict(n=len(values),negative=len(values)-len(kept),full=median(values),
                nonnegative_only=median(kept) if kept else None)


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    blocks=read('e9/run01/report/blocks.csv')
    raw=read('irqbench/report/load_pairs.csv')
    overview=read('irqbench/report/load_summary.csv')
    groups=defaultdict(list)
    for row in raw:
        if int(row['pulses']):
            groups[row['algorithm'],int(row['pulses'])].append(row)
    stats=[]
    removed=set()
    for (alg,d),rows in sorted(groups.items()):
        if len(rows)!=12 or len({r['block'] for r in rows})!=12:
            raise ValueError('Incomplete paired design')
        values=[change(r['xtest_us'],r['zero_us']) for r in rows]
        if median(values)<0:
            removed.add(d)
        stats.append(dict(experiment='load',algorithm=alg,contrast=f'{d}/0',**selection(values)))
    for alg in ['SHA256','AES-CBC']:
        g=[r for r in blocks if r['algorithm']==alg]
        if len(g)!=24:
            raise ValueError('Incomplete E9 controls')
        for treatment,ref in [('repeat','zero'),('three','zero'),('three','repeat'),('twelve','zero')]:
            stats.append(dict(experiment='E9',algorithm=alg,contrast=f'{treatment}/{ref}',
                              **selection([change(r[treatment],r[ref]) for r in g])))
    pta=read('e9/run01/report/pta.csv')
    for metric in ('workload_us','provider_us'):
        by={(int(r['block']),int(r['dose'])):r[metric] for r in pta}
        for d in (3,12):
            stats.append(dict(experiment='PTA',algorithm=metric,contrast=f'{d}/0',
                 **selection([change(by[i,d],by[i,0]) for i in range(12)])))
    write('selection_bias.csv',stats)
    write('without_dose.csv',[r for r in overview if int(r['dose']) not in removed])
    write('excluded_dose_pairs.csv',[r for r in raw if int(r['pulses']) in removed])
    lines=['# 负开销复核与排除敏感性分析','',
        '主报告保留原始配对。[全量结果](../../irqbench/report/report.md) · [去掉整档后的表](without_dose.csv) · [排除的配对](excluded_dose_pairs.csv) · [选择偏差试算](selection_bias.csv)','',
        '## 去掉整档','',
        f'六档数据中，至少一种算法配对中位数小于零的注入次数为 {sorted(removed)}。两种算法同步移除该档，保留 0 次对照。以下为事后敏感性分析。各档独立对同一零档配对，删掉一档不会改变其他档估计。','',
        '|算法|中断数|相对变化及 95% 区间|','|---|---:|---:|']
    for r in overview:
        if int(r['dose']) not in removed and int(r['dose']):
            x,lo,hi=[float(r[k]) for k in ('pct','lo','hi')]
            lines.append(f"|{r['algorithm']}|{r['dose']}|{x:+.2f}% [{lo:+.2f}%, {hi:+.2f}%]|")
    lines+=['','## 只保留非负配对会造成多大偏差','',
        '最后一列刻意按结果筛选，只用于演示选择偏差。E9 的 repeat/zero 是同一镜像下两轮零注入，three/repeat 将分母换成第二轮零注入。PTA 为旧版受控 SHA-256。','',
        '|实验|对象|对照|负值对数|全量中位数|只留非负后|','|---|---|---|---:|---:|---:|']
    for r in stats:
        value=r['nonnegative_only']
        text='无样本' if value is None else f'{value:+.2f}%'
        lines.append('|{experiment}|{algorithm}|{contrast}|{negative}/{n}|{full:+.2f}%|'.format(**r)+text+'|')
    lines+=['','## 负值实例','',
        '下表保留同一启动中 AES 的所有档位。若 0 次对照耗时偏高，同一分母会使多个配对同时出现负值。未记录宿主逐事件调度状态，无法确认具体波动来源。','',
        '|启动|算法|中断数|本档 µs|同启动零档 µs|配对变化|','|---|---|---:|---:|---:|---:|']
    for r in raw:
        if r['algorithm']=='AES-CBC' and int(r['block'])==11:
            lines.append(f"|11|AES-CBC|{r['pulses']}|{float(r['xtest_us']):.2f}|{float(r['zero_us']):.2f}|{float(r['pct']):+.2f}%|")
    (OUT/'report.md').write_text('\n'.join(lines)+'\n')
    print(OUT/'report.md')


if __name__=='__main__':
    main()
