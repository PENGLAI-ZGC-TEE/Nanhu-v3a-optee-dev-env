"""Compare native mean latency in whole xtest runs; no trace-based timing."""
from pathlib import Path
import argparse
from statistics import median
from . import standard as s
from .standard_plot import NAMES, values, fm, plt

LABELS=['2001 SHA-1','2002 SHA-256','2011 AES-128-ECB','2012 AES-256-CBC','AES-128-GCM','HMAC-SHA256']


def plot(out,stats,samples):
    font=s.ROOT/'build/thesis_ch5/Regular.otf'
    fm.fontManager.addfont(str(font))
    plt.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),
        'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,
        'axes.spines.right':False,'axes.edgecolor':'#9fb3c1','font.size':10,
        'text.color':'#183849','xtick.color':'#34536a','ytick.color':'#34536a'})
    fig,axs=plt.subplots(2,3,figsize=(12.5,7.5),sharey=True)
    fig.subplots_adjust(top=.80,bottom=.16,left=.075,right=.975,wspace=.16,hspace=.45)
    for ax,k,name in zip(axs.flat,s.CASES,NAMES,strict=True):
        ax.set_title(name,loc='left',fontsize=11,pad=8)
        ax.grid(axis='y',color='#e0e8ef',lw=.65)
        ax.axhline(0,color='#627584',lw=.8)
        ax.set_xticks(range(6),s.DOSES)
        for j,d in enumerate(s.DOSES):
            r=stats[k,d]
            lo,hi,m=[float(r[x]) for x in ('low','high','pct')]
            color='#768692' if not j else '#116886' if lo>0 else '#af5714'
            v=[float(t['pct']) for t in samples if t['case']==k and int(t['dose'])==d]
            ax.scatter([j+(.065*(a-2.5)) for a in range(len(v))],v,s=12,alpha=.5,color=color)
            ax.vlines(j,lo,hi,color=color,lw=1.4)
            ax.plot([j,j],[lo,hi],'_',color=color)
            ax.plot(j,m,'D',color=color,markersize=4)
    fig.text(.06,.925,'E7.3-D    xtest 原生平均耗时的配对变化',fontsize=17)
    fig.text(.06,.862,'散点表示各次启动，菱形表示中位数，竖线表示逐项 95% 自举区间。灰色为零注入复测，橙色表示区间下限不高于零。')
    fig.text(.015,.51,'平均耗时变化（%）',rotation=90,va='center')
    fig.text(.5,.08,'每 5,000 次正式调用注入的 IRQ45 次数（分档显示）',ha='center')
    fig.text(.06,.022,'每次启动独立执行各档 xtest，以三批零注入 mean 的中位数为参照。零档比较轮换零批与首尾零批均值。',fontsize=9)
    for ext in ('png','svg'):
        fig.savefig(out/f'xtest.{ext}',dpi=200)
    plt.close(fig)


def publish(out):
    rows,samples,data=[values(out/(name+'.csv')) for name in ('trials','pairs','summary')]
    stats={(r['case'],int(r['dose'])):r for r in data}
    plot(out,stats,samples)
    load=[r for r in data if int(r['dose'])]
    pairs=[r for r in samples if int(r['dose'])]
    zero=[r for r in samples if not int(r['dose'])]
    def negative(a):
        return sum(float(r['pct'])<0 for r in a)
    def interval(r):
        return f"{float(r['pct']):+.4f} [{float(r['low']):+.4f}, {float(r['high']):+.4f}]"
    lines=['# E7.3-D 第五版　xtest 原生平均耗时试测','',
        '## 计时与对照','',
        '单 hart 南湖 QEMU，默认时钟，安全增强系统 S。原生指标为 xtest 串口返回的 mean（μs）。每次完整运行固定一个中断档位，正式调用 5,000 次。没有从 OP-TEE 时间戳重新计算业务耗时。命令轨迹用于安排注入和检查中断是否位于整批业务窗口内。','',
        '四个编号用例使用 xtest -t benchmark，2001 为 SHA-1 1 KiB，2002 为 SHA-256 4 KiB，2011 为 AES-128-ECB 1 KiB，2012 为 AES-256-CBC 1 KiB。另两个为 1 KiB 的 xtest 参数化扩展用例。中断注入、顺序和统计方法为本研究设计。','',
        '六个客体并行，分别绑核，日志先写入内存。每次启动内每个用例先测零注入，再平衡轮换 0、50、100、200、400、800 次注入六档，最后复测零注入。各批均安排 800 个观测位置，未触发位置只读。注入等待返回后再继续调度。不同数据规模下的单次延迟不宜直接用于比较算法优劣。','',
        '每个非零档取同次启动同用例的三个零注入 mean 的中位数作基准。计算 100 ×（加载 mean / 基准 − 1）。跨 6 次启动报告中位数，按启动重采样 10,000 次形成逐项 95% 区间。每格只有 6 个配对，未校正多重比较。各档共用参照，不能当作独立重复。','',
        '## 结果','',
        f"共 {len(rows)} 批、{len(rows)*5000:,} 次正式调用。已核验 IRQ45 触发至返回的完整记录，其中触发时处于 REE 的有 {sum(int(x['ree']) for x in rows):,} 次，处于 TEE 的有 {sum(int(x['tee']) for x in rows):,} 次。命令边界覆盖整批，无法断定中断发生在单次密码运算内部。",'',
        f"{len(pairs)} 个非零配对中 {negative(pairs)} 个为负。30 个用例与负载组合中，{negative(load)} 个中位数为负，{sum(float(r['low'])>0 for r in load)} 个区间完全高于零。零注入复测的绝对变化中位数为 {median(abs(float(r['pct'])) for r in zero):.2f}%。",'',
        '表中每格为六次启动的原生 mean 中位数，单位 μs。零档先在每次启动内计算三个零注入 mean 的中位数。','',
        '|业务|零档|50 次|100 次|200 次|400 次|800 次|','|---|---:|---:|---:|---:|---:|---:|']
    for k,name in zip(s.CASES,LABELS):
        lines.append('|'+name+'|'+f"{float(stats[k,50]['base']):.2f}|"+'|'.join(f"{float(stats[k,d]['test']):.2f}" for d in s.DOSES[1:])+'|')
    lines+=['','下表为配对相对变化及区间（%）。先配对再汇总，因此不能由上表中位数相除得到。零重复比较轮换零批与首尾零批的均值。','',
        '|业务|零重复|50 次|100 次|200 次|400 次|800 次|','|---|---:|---:|---:|---:|---:|---:|']
    for k,name in zip(s.CASES,LABELS):
        lines.append('|'+name+'|'+'|'.join(interval(stats[k,d]) for d in s.DOSES)+'|')
    lines+=['','![原生计时逐次变化](xtest.png)','',
        '## 异常与敏感性检查','',
        f"如果改用首尾两次零注入 mean 的平均值作参照，30 个组合中有 {sum(float(r['pct'])*float(r['flank_pct'])<0 for r in load)} 个点估计改变符号。全部记录保留。",'',
        '|每批注入次数|负差配对数 / 36|负中位数组合数 / 6|区间完全为正的组合数 / 6|','|---|---:|---:|---:|']
    for d in s.DOSES[1:]:
        a=[r for r in load if int(r['dose'])==d]
        b=[r for r in pairs if int(r['dose'])==d]
        lines.append(f"|{d}|{negative(b)}|{negative(a)}|{sum(float(r['low'])>0 for r in a)}|")
    for op,label in [(min,'最小'),(max,'最大')]:
        r=op(pairs,key=lambda x:float(x['pct']))
        lines+=['',f"{label}差值在启动 {int(r['boot']):02} 的 {r['case']}、{r['dose']} 次注入档，加载 mean 为 {r['test']} μs，三个零注入 mean 分别为 {r['start_us']}、{r['rotated_us']}、{r['end_us']} μs，配对差值 {float(r['pct']):+.4f}%。"]
    lines+=['','串口 min、max、stddev、CV、mean 和吞吐率见 trials.csv。pairs.csv 保存逐次参照与带符号差值。summary.csv 包含各档统计和替代参照结果。并行仿真、宿主调度、设备观测和日志会影响经过时间。该试测不能直接推断真实硬件开销。']
    (out/'report.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    publish(parser.parse_args().out)
