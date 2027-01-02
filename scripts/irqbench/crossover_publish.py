"""Create plots and a Chinese report from audited crossover CSV tables."""
import argparse
from pathlib import Path
from statistics import median
from .standard_plot import NAMES, values, fm, plt, ROOT
from .crossover import CASES, DOSES
from .crossover_report import require


def chart(out,stats):
    n=int(stats[0]['n'])
    font=ROOT/'build/thesis_ch5/Regular.otf'
    fm.fontManager.addfont(str(font))
    plt.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),
        'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,
        'axes.spines.right':False,'axes.edgecolor':'#9fb3c1','font.size':10,
        'text.color':'#183849','xtick.color':'#34536a','ytick.color':'#34536a'})
    fig,axs=plt.subplots(2,3,figsize=(12,7),sharey=True)
    fig.subplots_adjust(top=.80,bottom=.17,left=.073,right=.975,wspace=.16,hspace=.47)
    for ax,name,k in zip(axs.flat,NAMES,CASES,strict=True):
        group=[r for r in stats if r['case']==k]
        require([int(r['dose']) for r in group]==list(DOSES),'dose sequence')
        ax.set_title(name,loc='left',fontsize=11,pad=8)
        ax.grid(axis='y',color='#e0e8ef',lw=.65)
        ax.axhline(0,color='#627584',lw=.8)
        ax.set_xticks(range(6),[d//2 for d in DOSES])
        for field,lo,hi,color,dx in [('pct','low','high','#14618e',-.09),
                                    ('path_pct','path_low','path_high','#bd5e1c',.09)]:
            x=[i+dx for i in range(6)]
            a,b,y=[[float(r[z]) for r in group] for z in (lo,hi,field)]
            ax.vlines(x,a,b,color=color,lw=1.3)
            ax.plot(x,y,'o' if dx<0 else 's',color=color,markersize=4)
            for z in (a,b):
                ax.plot(x,z,'_',color=color,markersize=6)
    fig.text(.06,.925,'E7.3-D    相邻窗口的业务耗时变化与中断路径时间占比',fontsize=17)
    fig.text(.06,.86,'●  业务耗时变化（相对配对零注入窗口）',color='#14618e',fontsize=11)
    fig.text(.45,.86,'■  触发至返回的累计时间占加载窗口时间的比例',color='#bd5e1c',fontsize=11)
    fig.text(.016,.51,'百分比（%）',rotation=90,va='center')
    fig.text(.5,.085,'每 100 次调用对应的 IRQ45 次数（分档显示）',ha='center')
    fig.text(.06,.022,f'每项 {n} 次启动，每次 10 对相邻窗口，每窗口 200 次调用。误差线为逐项 95% 自举区间。两项指标分母不同。',fontsize=9)
    for ext in ('png','svg'):
        fig.savefig(out/f'comparison.{ext}',dpi=220)
    plt.close(fig)


def publish(out,old=None):
    stats=values(out/'summary.csv')
    trials=values(out/'trials.csv')
    blocks=values(out/'blocks.csv')
    trends=values(out/'trends.csv')
    chart(out,stats)
    n=int(stats[0]['n'])
    def noise(rows):
        return median(abs(float(r['pct'])) for r in rows if int(r['dose'])==0)
    active=[r for r in stats if int(r['dose'])]
    neg=[r for r in active if float(r['pct'])<0]
    irqs=sum(int(r['irq']) for r in trials)
    tee=sum(int(r['tee']) for r in trials)
    def interval(r,key='pct'):
        return f"{float(r[key]):+.2f} [{float(r['low']):+.2f}, {float(r['high']):+.2f}]"
    lines=['# E7.3-D 同批次相邻窗口交叉实验','',
        '## 设计与评价指标','',
        '在单 hart 南湖 QEMU 的增强系统 S 上，保留安全优先 PLIC、优化 PMP 及原有安全保护。每次启动运行 6 个 xtest 用例和 6 个密度档。每轮计划 12 个客体并行，vCPU、I/O 与驱动分别绑核。共享宿主资源仍可能造成相关波动。','',
        '每批 5,000 次正式调用分为 20 段，每段 250 次。用第 26 次到第 226 次调用的 OP-TEE 命令入口时间差计量 200 个连续调用间隔，包含命令间隙。余下 50 个间隔用于隔开窗口。每两个相邻窗口配成一对，A 为只读对照，B 为指定负载。每批 5 对 AB 和 5 对 BA，按固定种子打乱。此处 A、B 只表示窗口顺序，整轮只使用 S 系统。','',
        '每窗口安排 32 个调度位置，加载窗口按档位注入 0、2、4、8、16、32 次 IRQ45，其他位置只读计数器。每批实际注入 0、20、40、80、160、320 次。加载窗口内密度与旧版相同。整批 xtest 均值保存在 trials.csv，仅用于复核。新版指标为窗口内的业务间隔变化，不能直接替换旧版整批调用均值。','',
        f'主指标取每对 100 ×（加载窗口时长 / 对照窗口时长 − 1），先对每次启动的 10 对取中位数，再对 {n} 次启动取中位数。按轮次分层，每项以启动为单位自举 10,000 次。逐项区间未校正多重比较。零档两侧都不注入。未筛除负差。','',
        '辅助指标取 10 个加载窗口内各中断触发到返回时间之和除以加载窗口总时间。事件不重叠，时间来自同一时钟。该比例包含等待时间，不能直接解释为 CPU 占用率或净性能损失。','',
        '## 结果','',f'完整回放 {len(trials)} 批、{len(trials)*10:,} 对窗口。{irqs:,} 次中断中触发时处于 REE 的有 {irqs-tee:,} 次，处于 TEE 的有 {tee:,} 次。每次都核对窗口边界、序列、Claim/Complete、返回上下文与可信端错误状态。','',
        f'30 个非零组合中，{len(neg)} 个点估计为负，{sum(float(r["low"])<=0<=float(r["high"]) for r in active)} 个区间包含零，{sum(float(r["low"])>0 for r in active)} 个区间完全高于零。合计法有 {sum(float(r["pooled"])<0 for r in active)} 个负点估计，说明统计口径会影响结果。区间跨零表示方向未确定。','']
    if old:
        before=noise(values(old/'blocks.csv'))
        lines+=[f'以零注入配对变化绝对值的中位数衡量重复性（旧版 72 个启动与用例组合，新版 {n*6} 个），旧版为 {before:.3f}%，新版为 {noise(blocks):.3f}%。两轮采集时间、统计量及计时范围均不同，差异不能全部归因于配对设计。','']
    lines+=['![窗口比较](comparison.png)','',
            '|业务|零重复|1 次|2 次|4 次|8 次|16 次|','|---|---:|---:|---:|---:|---:|---:|']
    for case,name in zip(CASES,NAMES):
        lines.append('|'+name+'|'+'|'.join(f"{float(x['pct']):+.2f}%" for x in stats if x['case']==case)+'|')
    lines+=['','表头次数按每 100 次业务调用折算。','',
            '## 辅助趋势分析','',
            '每次启动用六档密度拟合带自由截距的一元直线，斜率可正可负。表中单位为每 100 次调用多 1 次 IRQ45 对应的耗时变化百分点。此项探索性分析描述总体趋势，不要求相邻档位单调，也不能推出单次中断固定成本。','',
            '|用例|斜率中位数与 95% 区间|正斜率启动数|','|---|---:|---:|']
    lines.extend(f"|{r['case']}|{interval(r,'rate')}|{r['positive']}/{n}|" for r in trends)
    lines+=['','## 完整结果','',
        '以下均以百分比计。合计法先将每次启动内 10 个加载窗口时长相加，再与 10 个对照窗口的总时长比较，跨启动取中位数。与主指标的差异可用于检查极端值的影响。','',
        '|用例|每百次调用的中断数|配对变化与 95% 区间|合计法|中断路径占比|正差启动数|','|---|---:|---:|---:|---:|---:|']
    lines.extend(f"|{r['case']}|{int(r['dose'])//2}|{interval(r)}|{float(r['pooled']):+.2f}|{float(r['path_pct']):.2f}|{r['positive']}/{n}|" for r in stats)
    (out/'report.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--old',type=Path)
    args=parser.parse_args()
    publish(args.out,args.old)
