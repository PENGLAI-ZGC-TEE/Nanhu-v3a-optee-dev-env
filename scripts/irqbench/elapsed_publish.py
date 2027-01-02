"""Render the v4 default clock experiment. Keep negative observations visible."""
from pathlib import Path
import argparse
from statistics import median
import numpy as np
from .standard_plot import ROOT, fm, plt, values, NAMES
from .elapsed import CASES
from .elapsed_report import require, table

D=('1','2','4','8','16')
LABELS=['SHA-1','SHA-256','AES-128-ECB','AES-256-CBC','AES-128-GCM','HMAC-SHA256']


def chart(out,summary):
    font=ROOT/'build/thesis_ch5/Regular.otf'
    fm.fontManager.addfont(str(font))
    plt.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),
        'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,
        'axes.spines.right':False,'axes.edgecolor':'#9fb3c1','font.size':10,
        'text.color':'#183849','xtick.color':'#34536a','ytick.color':'#34536a'})
    fig,axs=plt.subplots(2,3,figsize=(12.5,7.5),sharey=True)
    fig.subplots_adjust(top=.80,bottom=.16,left=.075,right=.975,wspace=.16,hspace=.45)
    for ax,k,name in zip(axs.flat,CASES,NAMES,strict=True):
        ax.set_title(name,loc='left',fontsize=11,pad=8)
        ax.grid(axis='y',color='#e0e8ef',lw=.65)
        ax.axhline(0,color='#627584',lw=.8)
        ax.set_xticks(range(6),[0,1,2,4,8,16])
        for j,d in enumerate(('noise',*D)):
            r=summary[k,d]
            lo,hi,m=[float(r[x]) for x in ('low','high','estimate')]
            color='#768692' if not j else '#116886' if lo>0 else '#b2621c'
            ax.vlines(j,lo,hi,color=color,lw=1.6)
            ax.plot([j,j],[lo,hi],'_',color=color)
            ax.plot(j,m,'o',color=color,markersize=5)
    fig.text(.06,.925,'E7.3-D    默认时钟下各密度的业务窗口耗时变化',fontsize=17)
    fig.text(.06,.862,'点为 12 次启动的中位数，竖线为逐项 95% 自举区间。灰色为零重复对照，橙色表示区间下限不高于零。')
    fig.text(.015,.51,'耗时变化（%）',rotation=90,va='center')
    fig.text(.5,.08,'每 100 个调用间隔的 IRQ45 次数（分档显示）',ha='center')
    fig.text(.06,.022,'各档均为实测差值，未用回归直线替代。零档比较两次只读对照，其余各档以两个对照的均值为参照。',fontsize=9)
    for ext in ('png','svg'):
        fig.savefig(out/f'elapsed.{ext}',dpi=220)
    plt.close(fig)


def publish(out):
    rows,events,cycles,boots,stats=[values(out/(x+'.csv')) for x in ('windows','events','cycles','boots','summary')]
    require([len(a) for a in (rows,events,cycles,boots,stats)]==[3528,15624,504,72,42],'counts')
    s={(r['case'],r['metric']):r for r in stats}
    chart(out,s)
    def negatives(a,d):
        return sum(float(x[d])<0 for x in a)
    def ci(r):
        return f"{float(r['estimate']):+.3f} [{float(r['low']):+.3f}, {float(r['high']):+.3f}]"
    def count(field,keys):
        return sum(float(s[k,d][field])>0 for k in CASES for d in keys)
    lines=['# E7.3-D 第四版　默认时钟下的安全中断混合负载','',
      '## 研究问题与预定指标','',
      '在安全增强系统 S 上，安全中断密度增加时，可信密码业务的调用间隔是否随之延长？仅使用默认 QEMU 时钟，没有启用 icount。本轮未重新测量 B/S 整体加固开销。','',
      '每轮启动执行 6 个用例。每批 5,000 次调用，从第 41 次命令入口起取连续 4,900 个调用间隔，划分为 7 个区组，每个区组包含 7 个长度为 100 的窗口。窗口包含命令间隙。每组安排两个零中断对照和 1、2、4、8、16 次 IRQ45。按固定种子随机排列并轮换，保证每档在 7 个位置各出现一次。每个窗口保留 16 个设备访问位置，未注入处只读。','',
      '以同区组两个零对照的平均耗时为分母，计算各档相对变化。主指标取六个密度点两两连线的 15 个斜率中位数（Theil–Sen），其中零点为参照自身的零变化。斜率没有符号限制。先在每次启动内取 7 个区组的中位数，再取 12 次启动的中位数。逐项按启动重采样 10,000 次，取 2.5% 和 97.5% 分位数，不做多重比较校正。负差保留。','',
      '## 中断密度与业务耗时的关系','',
      f"72 批中有 {negatives(boots,'slope')} 批斜率为负。六个用例中 {count('low',['slope'])} 个的斜率区间完全为正。斜率单位为每百次调用增加一次中断所对应的耗时变化百分点。趋势无法证明每个档位的差异都显著。",'',
      '|用例|斜率及 95% 区间|正斜率启动数|去掉一个启动后斜率范围|',
      '|---|---:|---:|---:|']
    for k,name in zip(CASES,LABELS):
        r=s[k,'slope']
        v=[float(x['slope']) for x in boots if x['case']==k]
        loo=[median(v[:i]+v[i+1:]) for i in range(12)]
        lines.append(f"|{name}|{ci(r)}|{r['positive']}/12|[{min(loo):+.3f}, {max(loo):+.3f}]|")
    lines+=['','## 各档直接测量的相对变化','',
      f"共 30 个非零负载组合，{count('estimate',D)} 个点估计为正，{count('low',D)} 个逐项区间完全高于零。零重复比较同区组两个对照，作为噪声诊断。表中单位为 %。",'',
      '![窗口差异](elapsed.png)','',
      '|业务|零重复|1 次|2 次|4 次|8 次|16 次|','|---|---:|---:|---:|---:|---:|---:|']
    for k,name in zip(CASES,LABELS):
        lines.append('|'+name+'|'+'|'.join(ci(s[k,d]) for d in ('noise',*D))+'|')
    lines+=['','## 负差出现次数','',
      '每批含所有密度，五档共用零对照。每档 72 个批内估计来自 12 次启动和 6 个用例，不能将不同密度的估计看作独立运行。','',
      '|每百次中断数|区组负差 / 504|批内负差 / 72|每 100 个批内估计约有几次为负|跨启动负差 / 6|',
      '|---|---:|---:|---:|---:|']
    for d in ('noise',*D):
        n=negatives(boots,d)
        lines.append(f"|{d if d!='noise' else '零重复'}|{negatives(cycles,d)}|{n}|{100*n/72:.1f}|{sum(float(s[k,d]['estimate'])<0 for k in CASES)}|")
    dur=[(int(e['t6'])-int(e['t1']))/10 for e in events]
    tee=sum(int(e['ws']) for e in events)
    wait=[int(r['sched_wait_ns'])/1e6 for r in rows if r['cycle']=='0' and r['position']=='0']
    lines+=['','## 直接处理时间与异常检查','',
      f"共 72 批、360,000 次正式调用、15,624 次 IRQ45。触发时处于 REE 的有 {len(events)-tee:,} 次，处于 TEE 的有 {tee:,} 次。时钟为 10 MHz。陷入至返回 t6 − t1 的 P50、P95、P99 分别为 "+'、'.join(f'{x:.1f}' for x in np.percentile(dur,[50,95,99]))+" μs。该值包含仿真和日志影响，不包括触发至陷入的等待。不能等同于业务净增量或真实硬件中断延迟。",'',
      f"每批 vCPU 线程运行队列等待时间中位数为 {median(wait):.2f} ms，最大 {max(wait):.2f} ms。该计数覆盖整批及预热，未精确定位到单窗口。不能单凭它认定负差由调度造成。",'']
    lines+=['### 处理路径在窗口中所占时间','',
      '在每个非零窗口内，累加各次陷入到返回的时间，并除以该窗口的实测总时长。窗口内中断不重叠。先在每次启动内取 7 个窗口占比的中位数，再跨启动汇总。该辅助指标不用两个窗口相减，不能代替净耗时差。','',
      '|用例|1 次|2 次|4 次|8 次|16 次|','|---|---:|---:|---:|---:|---:|']
    direct=[]
    idx=np.random.default_rng(72603).integers(12,size=(10000,12))
    for k,name in zip(CASES,LABELS):
        items=[]
        for d in D:
            sub=[r for r in rows if r['case']==k and r['label']==d]
            v=np.array([median(float(r['share']) for r in sub if int(r['boot'])==i) for i in range(12)])
            lo,hi=np.percentile(np.median(v[idx],axis=1),[2.5,97.5])
            direct.append(dict(case=k,density=d,share=median(v),low=lo,high=hi))
            items.append(f"{median(v):.3f}%")
        lines.append('|'+name+'|'+'|'.join(items)+'|')
    table(out/'handler_share.csv',direct)
    lines+=['','### 异常样本','']
    for b in boots:
        if float(b['slope'])<0 or float(b['16'])<0:
            lines += [f"启动 {int(b['boot']):02}，用例 {b['case']}，趋势斜率 {float(b['slope']):+.3f}，每百次 16 次中断档净变化 {float(b['16']):+.3f}%。",'']
    for op,label in [(min,'最低'),(max,'最高')]:
        value,k,i,d=op((float(x[d]),x['case'],int(x['boot']),d) for x in boots for d in D)
        sub=[r for r in rows if r['case']==k and int(r['boot'])==i]
        z=[int(r['ticks'])/10000 for r in sub if r['label'] in ('zero','sham')]
        t=[int(r['ticks'])/10000 for r in sub if r['label']==d]
        lines+=[f"批内差值{label}的是启动 {i:02} 的 {k} 每百次 {d} 次中断档，为 {value:+.2f}%。该批 14 个零窗口耗时范围为 {min(z):.2f}–{max(z):.2f} ms，7 个对应加载窗口为 {min(t):.2f}–{max(t):.2f} ms。",'']
    lines+=['## 使用限制','',
      '三个单 hart 客体并行，分别绑定 vCPU、I/O 与驱动核心，原始日志先写入内存文件系统。宿主缓存及内存带宽共享，背景任务、QTest、日志和前一窗口的延续效应仍可能影响结果。判据包含镜像、启动参数、边界、序列、路由、Claim/Complete、寄存器恢复及业务返回状态。计时范围限定为正式业务窗口，未验证每次中断都发生在 TA 内部。']
    (out/'report.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    publish(parser.parse_args().out)
