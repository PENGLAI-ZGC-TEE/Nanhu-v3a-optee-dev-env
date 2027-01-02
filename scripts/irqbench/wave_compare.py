"""Compare historical and current native xtest batches without pooling."""
import argparse
from pathlib import Path
from statistics import median
from .standard_plot import values
from .standard_report import require,table,read
from .standard import ROOT,DOSES,CASES


def compare(out):
    top=out.parent
    base=read(top/'run02'/'plan.json')
    current=read(out/'plan.json')
    require([k for k in current if current[k]!=base[k]]==['pins'],'different inputs')
    old=ROOT/'build/e73d5/run01'
    h=read(old/'plan.json')
    require(h['standard']==current['standard'] and h['design']['cases']==current['commands'],'xtest commands')
    a,b=h['model']['images'],current['models']['S']['images']
    require([k for k in a if a[k]['sha256']!=b[k]['sha256']]==['qemu'],'historical images')
    rows=[]
    for label,p,n in [('第五版',old,6),('run01',top/'prior_review',12),('run02',top/'run02',12),('分轮复测',out,12)]:
        trials=values(p/'trials.csv')
        t=[r for r in trials if r.get('arm','S')=='S']
        require(len(t)==n*48,'S batches')
        ds={d:[] for d in DOSES}
        for i in range(n):
            for k in CASES:
                group=[x for x in t if x['case']==k and int(x['boot'])==i]
                z=[float(x['us']) for x in group if x['dose']=='0']
                require(len(z)==3,'zero')
                ds[0].append(100*(2*z[1]/(z[0]+z[2])-1))
                for d in DOSES[1:]:
                    y,=[float(x['us']) for x in group if int(x['dose'])==d]
                    ds[d].append(100*(y/median(z)-1))
        stats=values(p/('summary.csv' if n==6 else 'D.csv'))
        loads=[x for x in stats if int(x['dose'])]
        require(len(loads)==30,'cells')
        for k,j in enumerate(CASES):
            for d in DOSES[1:]:
                r,=[x for x in loads if x['case']==j and int(x['dose'])==d]
                require(abs(median(ds[d][k::6])-float(r['pct']))<1e-8,'replay')
        vals=sum((ds[d] for d in DOSES[1:]),[])
        record=dict(run=label,boots=n,noise=median(map(abs,ds[0])),negative=sum(v<0 for v in vals),
                    total=len(vals),pct=100*sum(v<0 for v in vals)/len(vals),
                    negative_cells=sum(float(x['pct'])<0 for x in loads),
                    positive_ci=sum(float(x['low'])>0 for x in loads),
                    upper_under5=sum(float(x['high'])<5 for x in loads),
                    **{f'n{d}':sum(v<0 for v in ds[d]) for d in DOSES[1:]})
        rows.append(record)
    table(out/'comparison.csv',rows)
    text=['# 统一口径复核 E7.3-D','',
          '逐批读取 xtest 的 mean，在同一 S 启动、同一用例内以三批零注入 mean 的中位数为参照。负差数表示带中断的批次耗时低于参照。零重复波动为中间零注入批与首尾两批均值之差的绝对百分比中位数。','',
          '|轮次|S 启动|零重复波动|负差数|负差率|中位数为负 / 30|区间全正 / 30|上限低于 5% / 30|',
          '|---|---:|---:|---:|---:|---:|---:|---:|']
    for x in rows:
        text.append('|{run}|{boots}|{noise:.3f}%|{negative}/{total}|{pct:.2f}%|{negative_cells}|{positive_ci}|{upper_under5}|'.format(**x))
    text+=['','|轮次|每档分母|50 次负差|100 次负差|200 次负差|400 次负差|800 次负差|',
           '|---|---:|---:|---:|---:|---:|---:|']
    for x in rows:
        text.append('|'+ '|'.join(map(str,[x['run'],x['boots']*6]+[x[f'n{d}'] for d in DOSES[1:]]))+'|')
    text+=['','第五版只测 S，6 个客体并行。其 S 系统的固件、设备树、OP-TEE、Linux 和 overlay 与分轮复测哈希一致，QEMU 可执行文件不同。统一实验限制了常规 PLIC 日志输出。run01、run02 为 12 对并行，本轮分两轮各 6 对，在同一批核心上互换次序。run02 与分轮复测的统一计划只在绑核数组上有差异，分轮安排另存于 waves.json。','',
           '每档与其他档共用同一零注入参照。负差率只作描述，配对数不能当作独立启动数。多轮采集时段不同，不能把波动变化全部归因于并发度或日志配置。各轮分别汇总，未合并样本。']
    (out/'comparison.md').write_text('\n'.join(text)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    compare(p.parse_args().out)
