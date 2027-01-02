"""E7.3-D: summarize effects, uncertainty and injection timing."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager as fm
from .standard import ROOT, CASES, DOSES, TARGETS
from .standard_report import table, require

NAMES=['2001   SHA-1  ·  1 KiB','2002   SHA-256  ·  4 KiB','2011   AES-128-ECB  ·  1 KiB',
       '2012   AES-256-CBC  ·  1 KiB','扩展   AES-128-GCM  ·  1 KiB','扩展   HMAC-SHA256  ·  1 KiB']


def distribution(path):
    offsets=[]
    actual=[]
    rows=[]
    for p in sorted(path.glob('??/raw.json')):
        for i,t in enumerate(json.loads(p.read_text())['trials']):
            done=[x for x,n in t['slots'] if n]
            lag=[x-v for (x,n),v in zip(t['slots'],TARGETS,strict=True) if n]
            offsets.extend(lag)
            same=sum(a==b for a,b in zip(done,done[1:]))
            actual.extend(done)
            rows.append(dict(boot=p.parent.name,position=i,case=t['case'],dose=t['dose'],
                             first_done=min(done,default=''),last_done=max(done,default=''),
                             max_lag=max(lag,default=''),same_progress=same))
    require(len(actual)==223200,'IRQ coverage')
    table(path/'timing.csv',rows)
    return min(actual),max(actual),np.percentile(offsets,99),max(offsets),sum(x['same_progress'] for x in rows)


def values(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def plot(path):
    font=ROOT/'build/thesis_ch5/Regular.otf'
    fm.fontManager.addfont(str(font))
    plt.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),
        'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,
        'axes.spines.right':False,'axes.edgecolor':'#9fb3c1','font.size':10,
        'text.color':'#183849','xtick.color':'#34536a','ytick.color':'#34536a'})
    data=values(path/'summary.csv')
    fig,axs=plt.subplots(2,3,figsize=(12,7),sharey=True)
    fig.subplots_adjust(top=.80,bottom=.17,left=.073,right=.975,wspace=.16,hspace=.47)
    for i,(ax,name,k) in enumerate(zip(axs.flat,NAMES,CASES,strict=True)):
        group=[r for r in data if r['case']==k and int(r['dose'])]
        require([int(r['dose']) for r in group]==list(DOSES[1:]),'dose sequence')
        y,lo,hi=[[float(x[key]) for x in group] for key in ('pct','low','high')]
        c='#14618e' if i<4 else '#087663'
        ax.set_title(name,loc='left',fontsize=11,color=c,pad=8)
        ax.grid(axis='y',color='#e0e8ef',lw=.65)
        ax.axhline(0,color='#627584',lw=.8)
        ax.axhline(5,color='#c77534',ls='--',lw=1)
        ax.set_xticks(range(5),DOSES[1:])
        ax.set_xlim(-.42,4.42)
        ax.vlines(range(5),lo,hi,color=c,lw=1.4)
        ax.plot(range(5),y,'o-',color=c,markersize=5,lw=1)
        for z in (lo,hi):
            ax.plot(range(5),z,'_',color=c,markersize=7)
    fig.text(.06,.925,'E7.3-D    安全中断负载与可信密码业务耗时',fontsize=17)
    fig.text(.06,.865,'增强系统内配对    /    每批 5,000 次正式调用    /    以同次启动、同一用例的零注入批次为参照',fontsize=10)
    fig.text(.016,.51,'耗时变化（%）',rotation=90,va='center')
    fig.text(.5,.085,'每批注入的 IRQ45 次数（分档显示）',ha='center')
    fig.text(.06,.022,'点为 12 次启动的配对变化中位数，竖线为 95% 自举置信区间，虚线标记 5%。横轴相邻档位的中断数翻倍。',fontsize=9)
    for ext in ('png','svg'):
        fig.savefig(path/f'load.{ext}',dpi=220)
    plt.close(fig)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path',type=Path)
    path=parser.parse_args().path
    print(distribution(path))
    plot(path)
