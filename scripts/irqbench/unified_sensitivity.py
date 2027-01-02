"""Check denominator identity, reference choice and sign stability after replay."""
from pathlib import Path
from statistics import median,mean
import argparse
from .standard_report import require,table
from .standard_plot import values
from . import standard as s
from .unified_publish import LABELS


def evaluate(out):
    trials=values(out/'trials.csv')
    pairs=values(out/'pairs.csv')
    results=values(out/'B2.csv')+values(out/'D.csv')
    require(len(pairs)==72 and len(trials)==792,'counts')
    checks=[]
    for row in pairs:
        i,k=row['boot'],row['case']
        a=[r for r in trials if (r['boot'],r['case'])==(i,k)]
        require(len(a)==11,'per-pair case')
        ref={}
        for arm in 'BS':
            zero=[float(r['us']) for r in a if r['arm']==arm and int(r['dose'])==0]
            require(zero==[float(row[f'{arm}_zero{j}_us']) for j in (1,2,3)],'zero means')
            ref[arm]=[median(zero),mean(zero),mean([zero[0],zero[-1]]),zero[0]]
            require(ref[arm][0]==float(row[arm]),'reference')
        for dose in s.DOSES:
            metric='D'+str(dose) if dose else 'B2'
            if dose:
                b=ref['S']
                y=[float(r['us']) for r in a if int(r['dose'])==dose and r['arm']=='S']
                require(len(y)==1,'load')
                y=y*4
            else:
                b,y=ref['B'],ref['S']
            delta=[100*(right/left-1) for left,right in zip(b,y)]
            require(abs(delta[0]-float(row[metric]))<1e-9,'wrong denominator')
            checks.append(dict(boot=i,case=k,dose=dose,metric=metric,primary=delta[0],
                               mean3=delta[1],flanks=delta[2],first=delta[3]))
    summaries=[]
    for r in results:
        k,d=r['case'],int(r.get('dose',0))
        sub=[x for x in checks if (x['case'],x['dose'])==(k,d)]
        vals={key:median(x[key] for x in sub) for key in ('primary','mean3','flanks','first')}
        require(len(sub)==12 and abs(vals['primary']-float(r['pct']))<1e-9,'pair mismatch')
        summaries.append(dict(case=k,dose=d,metric=sub[0]['metric'],**vals,
            sign_change=int(min(vals.values())<0<max(vals.values())),
            loo_min=r['loo_min'],loo_max=r['loo_max']))
    table(out/'reference_check.csv',summaries)
    table(out/'reference_pairs.csv',checks)
    text=['# 参照选择与负差复核','',
          '从 792 条 xtest 记录独立重算 72 个 B、S 零注入参照对。逐对比对 72 个整体加固变化及 360 个负载变化。B2 以 B 为分母，每档 D 以同一行的 S 为分母。','',
          '主统计取三批零注入 mean 的中位数。下表额外检查三批平均、首尾两批平均及仅用首批时结果的敏感性。所有列均对 12 个配对百分比取中位数。原始数据见 reference_pairs.csv。','',
          '|用例|比较|主结果 %|三批平均 %|首尾平均 %|仅首批 %|去掉任一对的主结果范围 %|',
          '|---|---|---:|---:|---:|---:|---:|']
    labels=dict(zip(s.CASES,LABELS))
    for x in summaries:
        text.append(f"|{labels[x['case']]}|{x['metric']}|{x['primary']:+.3f}|{x['mean3']:+.3f}|{x['flanks']:+.3f}|{x['first']:+.3f}|[{float(x['loo_min']):+.3f}, {float(x['loo_max']):+.3f}]|")
    text+=['','## 按注入次数统计负差','',
           '各档合并六个用例，72 个百分比来自 12 对启动。D50 至 D800 共用同一组 S 参照，不视作 360 次独立启动。','',
           '|比较|负差数 / 72|负差比例|参照选择导致符号改变的用例数 / 6|','|---|---:|---:|---:|']
    for d in s.DOSES:
        z=[x for x in checks if x['dose']==d]
        n=sum(x['primary']<0 for x in z)
        m=sum(x['sign_change'] for x in summaries if x['dose']==d)
        text.append(f"|{z[0]['metric']}|{n}|{100*n/72:.2f}%|{m}|")
    (out/'sensitivity.md').write_text('\n'.join(text)+'\n')
    print('Verified all 72 shared S references and 432 paired changes.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    evaluate(p.parse_args().out)
