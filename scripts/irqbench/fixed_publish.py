"""Publish matched-window work estimates separately from elapsed guest time."""
import argparse
from pathlib import Path
from statistics import median
import numpy as np
from .fixed_clock import CASES, DOSES
from .fixed_report import require, table
from .standard_plot import ROOT, fm, plt, values, NAMES

LABELS=['SHA-1','SHA-256','AES-128-ECB','AES-256-CBC','AES-128-GCM','HMAC-SHA256']
DENSITIES=[d//20 for d in DOSES]


def load(path):
    rows=values(path/'trials.csv')
    stats=values(path/'summary.csv')
    events=values(path/'events.csv')
    require((len(rows),len(stats),len(events))==(432,36,44640),'missing records')
    return rows,stats,events


def counts(rows):
    for d in DENSITIES:
        v=np.array([float(r['pct']) for r in rows if int(r['density'])==d])
        require(len(v)==72,'incomplete density')
        yield dict(density=d,n=len(v),negative=int(sum(v<0)),zero=int(sum(v==0)),
                   positive=int(sum(v>0)),median_abs=median(abs(v)),minimum=min(v),maximum=max(v))


def chart(root,fixed,normal):
    font=ROOT/'build/thesis_ch5/Regular.otf'
    fm.fontManager.addfont(str(font))
    plt.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),
        'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,
        'axes.spines.right':False,'axes.edgecolor':'#9fb3c1','font.size':10,
        'text.color':'#183849','xtick.color':'#34536a','ytick.color':'#34536a'})
    fig,axs=plt.subplots(2,3,figsize=(12.5,7.5),sharey=True)
    fig.subplots_adjust(top=.80,bottom=.16,left=.075,right=.975,wspace=.16,hspace=.45)
    for ax,name,k in zip(axs.flat,NAMES,CASES,strict=True):
        ax.set_title(name,loc='left',fontsize=11,pad=8)
        ax.grid(axis='y',color='#e0e8ef',lw=.65)
        ax.axhline(0,color='#627584',lw=.8)
        ax.set_xticks(range(6),DENSITIES)
        for j,d in enumerate(DENSITIES):
            v=[float(r['pct']) for r in fixed[0] if r['case']==k and int(r['density'])==d]
            r=next(r for r in fixed[1] if r['case']==k and int(r['density'])==d)
            ax.scatter(j+np.linspace(-.17,.17,len(v)),v,s=11,alpha=.62,
                       color=['#b74324' if x<0 else '#70a9b9' for x in v],linewidth=0)
            ax.vlines(j,float(r['low']),float(r['high']),lw=1.6,color='#133e69')
            ax.plot(j,float(r['pct']),'_',markersize=12,color='#133e69',markeredgewidth=2)
    fig.text(.06,.925,'E7.3-D    固定指令时钟下的配对窗口变化',fontsize=17)
    fig.text(.06,.862,'散点为 12 次启动的原始配对差异，橙色标记负差。深蓝横线为中位数，竖线为逐项 95% 自举区间。')
    fig.text(.015,.51,'虚拟时间变化（%）',rotation=90,va='center')
    fig.text(.5,.08,'每 100 个调用间隔的 IRQ45 次数（分档显示）',ha='center')
    fig.text(.06,.022,'每个窗口 2,000 个调用间隔。零档两侧均为只读对照。固定时钟结果用于估计执行工作量，不能换算为硬件耗时。',fontsize=9)
    for ext in ('png','svg'):
        fig.savefig(root/f'work.{ext}',dpi=220)
    plt.close(fig)

    fig,ax=plt.subplots(figsize=(10,4.8))
    fig.subplots_adjust(top=.78,left=.09,right=.97,bottom=.24)
    x=np.arange(6)
    for shift,data,color,name in [(-.18,normal,'#b66b36','默认时钟'),(.18,fixed,'#116886','固定指令时钟')]:
        y=[a['negative'] for a in counts(data[0])]
        bars=ax.bar(x+shift,y,.34,color=color,label=name)
        ax.bar_label(bars,padding=3)
    ax.set_ylim(0,72)
    ax.set_xticks(x,['0（对照）','1','2','4','8','16'])
    ax.set_ylabel('负差次数')
    ax.set_xlabel('每 100 个调用间隔的 IRQ45 次数')
    ax.legend(frameon=False,ncol=2,loc='upper right')
    fig.text(.06,.89,'E7.3-D    每档 72 次配对测量中的负差次数',fontsize=16)
    fig.text(.06,.04,'每档包含 6 个用例，每项 12 次启动。两种时钟与绑核配置不同，结果分别统计。',fontsize=9)
    for ext in ('png','svg'):
        fig.savefig(root/f'negative.{ext}',dpi=220)
    plt.close(fig)


def publish(root):
    fixed,normal=[load(root/p) for p in ('run01','normal01')]
    chart(root,fixed,normal)
    lines=['# E7.3-D 第三版　固定指令时钟和默认时钟下的配对测量','',
           '## 结论适用范围','',
           '固定时钟回答同等调用量下，处理安全中断带来多少额外执行工作。默认时钟回答在当前仿真环境下，加载窗口实际经过的客体时间变化多少。每项保留所有带符号差值，单次为负表示加载窗口更短。两种结果分开报告，不能用前一项替代后一项。','',
           '![各密度负差次数](negative.png)','']
    totals=[]
    for name,dataset in [('固定指令时钟',fixed),('默认时钟',normal)]:
        rows,stats,events=dataset
        a=list(counts(rows))
        totals.extend(dict(clock=name,**x) for x in a)
        n=sum(t['negative'] for t in a[1:])
        z=sum(t['zero'] for t in a[1:])
        ci=sum(float(t['low'])>0 for t in stats if int(t['dose']))
        tee=sum(int(t['tee']) for t in rows)
        lines+=[f'## {name}','',
            f'360 次有中断的完整配对测量中，负差 {n} 次（{n/3.6:.2f}%），相等 {z} 次，正差 {360-n-z} 次。30 个非零组合中，{ci} 个逐项 95% 区间完全高于零。零注入的绝对差中位数为 {a[0]["median_abs"]:.4f}%。','',
            f'复核 44,640 次 IRQ45，触发时处于 REE 的有 {44640-tee:,} 次，处于 TEE 的有 {tee:,} 次。窗口允许中断发生在两次 TA 调用之间。','',
            '|每百次中断数|负差 / 72|零差|正差|最小变化 %|最大变化 %|',
            '|---|---:|---:|---:|---:|---:|']
        lines.extend(f"|{t['density']}|{t['negative']}|{t['zero']}|{t['positive']}|{t['minimum']:+.4f}|{t['maximum']:+.4f}|" for t in a)
        lines+=['','以下列出零对照和非零负载的极值，原始时长单位为本组时钟刻度。每项均参与汇总。','',
                '|类别|启动编号|用例|每百次中断数|对照时长|加载时长|变化 %|',
                '|---|---:|---|---:|---:|---:|---:|']
        for flag,label in [(False,'零对照'),(True,'加载')]:
            subset=[x for x in rows if bool(int(x['dose']))==flag]
            for f,text in [(min,'最小'),(max,'最大')]:
                r=f(subset,key=lambda x:float(x['pct']))
                lines.append(f"|{label}{text}|{int(r['boot']):02}|{r['case']}|{r['density']}|{r['base_ticks']}|{r['test_ticks']}|{float(r['pct']):+.4f}|")
        if dataset is fixed:
            lines+=['','![固定时钟逐次测量](work.png)']
        lines+=['','各项配对变化中位数及逐项 95% 置信区间均以百分比表示。','',
                '|业务|零重复|1 次|2 次|4 次|8 次|16 次|','|---|---:|---:|---:|---:|---:|---:|']
        for k,label in zip(CASES,LABELS):
            lines.append('|'+label+'|'+'|'.join(f"{float(r['pct']):+.3f} [{float(r['low']):+.3f}, {float(r['high']):+.3f}]" for r in stats if r['case']==k)+'|')
        duration=np.array([int(r['handler']) for r in events])
        quant=np.percentile(duration,[50,95,99])
        unit='虚拟时钟刻度' if dataset is fixed else '客体时钟刻度'
        lines+=['',f'直接观测从陷入到返回的间隔 t6 − t1，按事件汇总的 P50、P95、P99 分别为 {quant[0]:.1f}、{quant[1]:.1f}、{quant[2]:.1f} 个{unit}，最小值为 {min(duration)}。每刻度对应所选时钟的 100 ns。直接间隔不含触发至陷入的等待时间，与业务净变化的定义不同。','']
        lines+=['|用例|每百次 1 次|2 次|4 次|8 次|16 次|','|---|---:|---:|---:|---:|---:|']
        for k,label in zip(CASES,LABELS):
            lines.append('|'+label+' 的处理时间占比|'+'|'.join(f"{float(r['handler_pct']):.3f}%" for r in stats if r['case']==k and int(r['dose']))+'|')
        lines+=['','处理时间占比取每次启动的 Σ(t6 − t1) / 加载窗口时长，再取 12 次启动中位数。观测包括日志和调度影响，不能作为硬件 CPU 利用率。','']
    table(root/'frequency.csv',totals)
    lines+=['## 采集与复核','',
       '单 hart 南湖 QEMU 使用安全增强系统 S 和相同 OP-TEE、OpenSBI、PLIC 镜像。两组各启动 12 次，每次运行 6 项 xtest 业务和 6 档负载。每批正式调用 5,000 次。分成两个 2,500 次调用的区段，每段按第 251 至第 2,251 次命令入口的客体时间差计量 2,000 个连续调用间隔。计时包含调用间隙。每个组合有 6 次先加载、6 次先对照。','',
       '两侧均按进度安排 320 个访问位置。加载侧分别触发 0、20、40、80、160、320 次 IRQ45，其他位置只读。无中断对照侧全部只读。两次中断之间等待返回。逐次复核 QTest、时钟边界、序号、Claim/Complete、上下文、可信端状态和 xtest 结果。有效性不依赖差值符号。','',
       '每批只生成一个有符号的变化值 100 ×（加载窗口时长 / 对照窗口时长 − 1）。各用例、各档位分别对 12 次启动取中位数，按启动自举 10,000 次，报告 2.5% 与 97.5% 分位数，未校正多重比较。样本负差率不能解释为未来发生概率。','',
       '固定组使用 QEMU -icount shift=1,sleep=off，虚拟时钟按每条指令 2 ns 推进，空闲时可能跳至下一定时器。该指标是工作量近似，不能等同于精确退休指令数、真实周期或物理硬件延迟。默认时钟受宿主调度、模拟器事件与日志影响。两组运行时段重叠，vCPU 分用不同物理核心，部分辅助线程共享物理核心。不能将组间差异全部归因于时钟。','',
       'run01 和 normal01 各自保存 plan.json、逐次 trials.csv、逐事件 events.csv 及分组 summary.csv。零档的指定加载侧没有中断，出现负差用于估计噪声。']
    (root/'report.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    publish(parser.parse_args().root)
