"""Generate the shared six-case table and separate B2 and D estimates."""
import argparse
from pathlib import Path
from statistics import median
import numpy as np
from . import standard as s
from .standard_plot import NAMES, values, fm, plt
from .standard_report import table,require

LABELS=['2001 SHA-1','2002 SHA-256','2011 AES-128-ECB','2012 AES-256-CBC','AES-128-GCM','HMAC-SHA256']
D=s.DOSES[1:]


def chart(root,stats,loads):
    font=s.ROOT/'build/thesis_ch5/Regular.otf'
    fm.fontManager.addfont(str(font))
    plt.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),
        'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,
        'axes.spines.right':False,'axes.edgecolor':'#9fb3c1','font.size':10,
        'text.color':'#183849','xtick.color':'#34536a','ytick.color':'#34536a'})
    def guides(ax):
        ax.grid(axis='y',color='#e0e8ef',lw=.65)
        ax.axhline(0,color='#627584',lw=.8)
        ax.axhline(5,color='#b66b36',ls='--',lw=.9)

    def dot(ax,j,r,color):
        lo,hi,m=[float(r[t]) for t in ('low','high','pct')]
        ax.vlines(j,lo,hi,color=color,lw=1.5)
        ax.plot([j,j],[lo,hi],'_',color=color,markersize=8)
        ax.plot(j,m,'o',color=color,markersize=5)

    def save(fig,name):
        for ext in ('png','svg'):
            fig.savefig(root/f'{name}.{ext}',dpi=220)
        plt.close(fig)

    fig,ax=plt.subplots(figsize=(11.5,5.6))
    fig.subplots_adjust(top=.74,bottom=.21,left=.085,right=.96)
    guides(ax)
    for j,k in enumerate(s.CASES):
        r=stats[k]
        color='#116886' if j<4 else '#087663'
        dot(ax,j,r,color)
        ax.annotate(f"{float(r['pct']):+.2f}%",(j,float(r['pct'])),xytext=(9,-3),
                    textcoords='offset points',fontsize=10,color=color)
    ax.set_xlim(-.42,5.67)
    ax.set_xticks(range(6),[x.replace(' ','\n',1) if i<4 else '扩展\n'+x for i,x in enumerate(LABELS)])
    ax.set_ylabel('配对耗时变化（%）')
    fig.text(.06,.90,'E7.3-B2    零注入时的整体加固开销',fontsize=17)
    fig.text(.06,.81,'B 为原始 PLIC，S 为安全增强型 PLIC。两套系统均启用 PMP 优化，使用同一 OP-TEE 业务观测镜像。')
    fig.text(.06,.035,'点为 12 对启动的配对中位数，竖线为逐项 95% 自举区间，虚线标出 5%。每次启动取三批 xtest mean 的中位数。',fontsize=9)
    save(fig,'B2')

    fig,axs=plt.subplots(2,3,figsize=(12.5,7.5),sharey=True)
    fig.subplots_adjust(top=.80,bottom=.16,left=.075,right=.975,wspace=.16,hspace=.45)
    for ax,k,name in zip(axs.flat,s.CASES,NAMES,strict=True):
        ax.set_title(name,loc='left',fontsize=11,pad=8)
        guides(ax)
        ax.set_xticks(range(len(D)),D)
        ax.set_xlim(-.45,len(D)-.55)
        for j,d in enumerate(D):
            dot(ax,j,loads[k,d],'#116886')
    fig.text(.06,.925,'E7.3-D    安全中断负载下的额外业务耗时',fontsize=17)
    fig.text(.06,.862,'与 B2 共用增强系统 S 的零注入数据。点为 12 次启动的配对中位数，竖线为逐项 95% 自举区间，虚线标出 5%。')
    fig.text(.015,.51,'平均耗时变化（%）',rotation=90,va='center')
    fig.text(.5,.08,'每 5,000 次正式调用注入的 IRQ45 次数（分档显示）',ha='center')
    fig.text(.06,.022,'各档独立执行完整 xtest，采用默认时钟。每一档均相对同次启动同一用例的 S 零注入参照计算。',fontsize=9)
    save(fig,'D')


def publish(root):
    trials,pairs,b2,drows,audit=[values(root/(f+'.csv')) for f in ('trials','pairs','B2','D','audit')]
    require([len(x) for x in (trials,pairs,b2,drows,audit)]==[792,72,6,30,24],'record counts')
    bs={r['case']:r for r in b2}
    ds={(r['case'],int(r['dose'])):r for r in drows}
    data=[]
    for k in s.CASES:
        a=bs[k]
        require(all(a['test']==ds[k,d]['base'] for d in D),'shared S')
        data.append(dict(case=k,B_us=a['base'],S_us=a['test'],
                         **{f'S_IRQ{d}_us':ds[k,d]['test'] for d in D}))
    table(root/'latency_us.csv',data)
    chart(root,bs,ds)
    def ci(r):
        return f"{float(r['pct']):+.3f} [{float(r['low']):+.3f}, {float(r['high']):+.3f}]"
    def count(seq,key,t):
        return sum(float(r[key])<t for r in seq)
    def interpretation(seq):
        return (f"{len(seq)} 项中有 {count(seq,'pct',0)} 项点估计为负，"
                f"{sum(float(r['low'])>0 for r in seq)} 项的区间完全高于零，"
                f"{count(seq,'pct',5)} 项点估计低于 5%，{count(seq,'high',5)} 项区间上限低于 5%。")
    def line(items):
        return '|'+'|'.join(map(str,items))+'|'
    waves=(root/'waves.json').is_file()
    parallel='分两轮执行，每轮六对并行，每轮各三对先 B 和先 S' if waves else '12 对之间并行'
    cores='两轮在同一组核心上互换 B、S 的先后顺序' if waves else '先 B 与先 S 两组使用不同核心'
    lines=['# E7.3-B2 与 E7.3-D 统一对照实验','',
      '## 方法','',
      '单 hart 南湖 QEMU、8 GiB、默认时钟。B 使用原始 PLIC，S 使用安全优先仲裁的增强型 PLIC。两者保留各自的优化 PMP 固件和设备树，OP-TEE、Linux、overlay 按镜像哈希核对一致。S-IRQ 在运行 S 的同一个进程里注入安全中断。没有启用 icount。','',
      '两套测试程序使用同一组 CPU 和平台观测目标文件，B 链接历史原始 PLIC 对象，S 在构建目录副本中仅对 IRQ44 和 IRQ45 打印常规领取与完成日志。两者均保留异常诊断。原有策略和固件不变。OP-TEE 记录命令进度以安排注入。轨迹时间戳只用于核验，业务耗时直接读取 xtest 的 mean。','',
      f'共 12 对启动。每对两套系统依次运行且复用相同的 vCPU、I/O 和驱动核心，6 对先 B，6 对先 S。{parallel}，日志先写入内存。每对内逐用例顺序一致。每项在 B 运行三批零注入，在 S 运行三批零注入和五批加载。S 的中间六批按平衡顺序轮换，包括一批零注入。每批 5,000 次正式调用，均设置 800 个访问位置。未注入的位置执行只读访问，逐次等待中断返回。','',
      '2001 为 SHA-1，2002 为 SHA-256，2011 为 AES-128-ECB 加密，2012 为 AES-256-CBC 加密。另测 AES-128-GCM 加密和 HMAC-SHA256 参数化用例。2002 处理 4 KiB，其余处理 1 KiB。','',
      '## 原生平均耗时（μs）','',
      '每次启动的零注入值取三批 mean 的中位数。每个用例和配对编号只有一个 S 值，既是 B2 的增强组，又是 D 的分母。每列再跨 12 对启动取中位数。表头的次数指每 5,000 次正式调用注入的 IRQ45 数量。','',
      '|用例|B|S|50 次|100 次|200 次|400 次|800 次|','|---|---:|---:|---:|---:|---:|---:|---:|']
    for name,r in zip(LABELS,data):
        lines.append(line([name]+[f'{float(x):.2f}' for x in list(r.values())[1:]]))
    lines+=['','## B2　整体加固开销','',
      '每对计算 100 × (S / B − 1)。区间以启动对为单位自举 10,000 次，报告中位数及 2.5% 和 97.5% 分位数。未做多重比较校正。先配对再汇总，不能直接用上表的中位数相除恢复。', '',
      interpretation(b2),'','![B2](B2.png)','',
      '|用例|开销及 95% 区间（%）|负差数 / 12|先 B（%）|先 S（%）|','|---|---:|---:|---:|---:|']
    for name,r in zip(LABELS,b2):
        lines.append(line([name,ci(r),r['negative'],f"{float(r['BS']):+.2f}",f"{float(r['SB']):+.2f}"]))
    lines+=['','## D　额外中断开销','',
      '每次增强系统启动内计算 100 × (S-IRQ / S − 1)。各档共用同一个参照，区间按启动重采样。B2 与 D 的分母不同。', '',
      interpretation(drows),'','![D](D.png)','',
      '|用例|50 次|100 次|200 次|400 次|800 次|','|---|---:|---:|---:|---:|---:|']
    for name,k in zip(LABELS,s.CASES):
        lines.append(line([name]+[ci(ds[k,d]) for d in D]))
    lines+=['','## 复测差异与异常样本','',
      '零重复将同一系统中间的零注入批次与首尾两批均值比较。下表汇总每档 72 个配对变化，来自六个用例与十二对启动，不能视作 72 次独立启动。所有负差均保留。','',
      '|比较项|负差数 / 72|差值绝对值中位数（%）|最小值（%）|最大值（%）|','|---|---:|---:|---:|---:|']
    for col in ['B_noise','S_noise','B2',*[f'D{d}' for d in D]]:
        arr=np.array([float(x[col]) for x in pairs])
        lines.append(line([col,int(sum(arr<0)),f'{median(abs(arr)):.3f}',f'{min(arr):+.3f}',f'{max(arr):+.3f}']))
    for label,keys in [('B2',['B2']),('D',[f'D{d}' for d in D])]:
        vals=[(float(x[key]),key,x) for x in pairs for key in keys]
        for func,kind in [(min,'最小'),(max,'最大')]:
            v,key,x=func(vals,key=lambda z:z[0])
            side='B' if label=='B2' else 'S'
            r='S' if label=='B2' else 'IRQ'+key[1:]
            lines+=['',f"{key} {kind}单对变化为 {v:+.3f}%，来自第 {int(x['boot']):02} 对的 {x['case']}。{side} 参照为 {float(x[side]):.3f} μs，测量为 {float(x[r]):.3f} μs。"]
    irq=sum(int(r['ree'])+int(r['tee']) for r in audit)
    tee=sum(int(r['tee']) for r in audit)
    lines+=['','## 复核范围','',
      f"共 {len(trials)} 批、{len(trials)*5000:,} 次正式调用、{irq:,} 次安全中断。触发时位于 REE 的有 {irq-tee:,} 次，位于 TEE 的有 {tee:,} 次。逐条检查触发与返回处于整批正式命令窗口内，核验序号、路由、Claim/Complete、上下文及可信状态。此判据不能保证中断直接抢占每次密码运算。",'',
      f'不同启动之间共享宿主资源，B 与 S 的程序长度和设备诊断量不同，仍可能出现顺序效应和计时波动。{cores}，组间差异不能单独归因于顺序。结果适用于所测仿真环境。','',
      '原始数据按 00-B 至 11-S 存放。trials.csv 包含每次 xtest 原生统计，pairs.csv 保存每对的三次零测量、共用 S 和带符号变化，B2.csv 和 D.csv 保存区间与逐一剔除敏感性结果。audit.csv 列出每次启动的日志核验计数，启动阶段已有的 PLIC 寄存器边界诊断保留。']
    (root/'report.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    publish(p.parse_args().out)
