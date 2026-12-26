"""E9 boot-level inference, deterministic evidence replay and figures."""
import csv
import io
import json
import statistics as st
from collections import Counter
import numpy as np

from .check import load, secure_replay, require
from .collect import COMMANDS, SEED, plan
from .model import ROOT, HERE, put, sha

ARMS=('base','zero','repeat','three','twelve')
CONTRASTS=(('zero','base'),('repeat','zero'),('three','zero'),('twelve','zero'),('twelve','three'))


def interval(values):
    v=np.asarray(values,dtype=float)
    boot=np.random.default_rng(SEED).choice(v,(10000,len(v)),replace=True)
    lo,hi=np.quantile(np.median(boot,axis=1),[.025,.975])
    return dict(estimate=float(np.median(v)),lo=float(lo),hi=float(hi))


def contrasts(rows,metrics,pairs,n,arm_key='arm'):
    groups={(t['block'],t[arm_key]):t for t in rows}
    require(len(groups)==len(rows),'duplicate arm')
    result=[]
    for metric in metrics:
        for a,b in pairs:
            values=[]
            for i in range(n):
                x,y=groups[i,a][metric],groups[i,b][metric]
                require(min(x,y)>0,'invalid duration')
                values.append((x/y-1)*100)
            result.append(dict(metric=metric,contrast=f'{a}/{b}',n=n,
                **interval(values),lower_count=sum(v<0 for v in values),
                omit22=st.median(v for i,v in enumerate(values) if i!=22) if n==24 else ''))
    return result


def summarize(out):
    trials,pulses,operations=load(out)
    meta=json.loads((out/'plan.json').read_text())
    secure,events=secure_replay(out/'secure',meta['cpus'])
    require(len(trials)==240 and len(pulses)==720 and len(operations)==48000
            and len(secure)==36 and len(events)==180,'coverage')
    comparisons=[]
    blocks=[]
    overlap=[]
    for alg in COMMANDS:
        rows=[x for x in trials if x['algorithm']==alg]
        arms=[dict(plan(i,'hardened'))[alg] for i in range(24)]
        require(len(set(arms))==24,'unbalanced treatment order')
        changes=contrasts(rows,['xtest_us','command_us','syscall_us','envelope_us','mib_s'],CONTRASTS,24)
        comparisons.extend(dict(algorithm=alg,**c) for c in changes)
        for i in range(24):
            v={x['arm']:x['xtest_us'] for x in rows if x['block']==i}
            blocks.append(dict(algorithm=alg,block=i,order=' '.join(arms[i]),**v,
                 **{a+'_pct':100*(v[a]-v['zero'])/v['zero'] for a in ARMS[2:]}))
        for arm in ('three','twelve'):
            sub=[x for x in pulses if x['algorithm']==alg and x['arm']==arm]
            overlap.append(dict(algorithm=alg,arm=arm,n=len(sub),
                m_claim=sum(p['ctx']==0 for p in sub),
                inside_command=sum(p['t0_index']>=0 for p in sub),
                arrival_in_syscall=sum(p['t0_region']=='syscall' for p in sub),
                trap_in_syscall=sum(p['t1_region']=='syscall' for p in sub),
                same_syscall=sum(p['same_syscall'] for p in sub)))
    trusted=contrasts(secure,['workload_us','provider_us'],[(3,0),(12,0)],12,'dose')
    return dict(trials=trials,commands=operations,events=pulses,overlap=overlap,
                blocks=blocks,contrasts=comparisons,pta=secure,pta_events=events,pta_contrasts=trusted)


def as_csv(rows):
    f=io.StringIO()
    w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode()


def plot(tabs,path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    plt.rcParams.update({'axes.spines.top':False,'axes.spines.right':False,
        'axes.labelcolor':'#173651','text.color':'#173651','pdf.fonttype':42,
        'svg.fonttype':'none','axes.titleweight':'bold','font.size':10})
    colors=['#156798','#047d6e']
    with PdfPages(path/'figures.pdf') as pdf:
        for name in ('paired','overlap'):
            fig,ax=plt.subplots(figsize=(8.6,4.5),layout='constrained')
            ax.set_axisbelow(True)
            ax.grid(axis='x',color='#dce7ec')
            if name=='paired':
                for j,alg in enumerate(COMMANDS):
                    rows=[x for x in tabs['contrasts'] if x['algorithm']==alg
                          and x['metric']=='xtest_us'][1:4]
                    for k,row in enumerate(rows):
                        y=2-k-.24*j
                        dots=[x[ARMS[k+2]+'_pct'] for x in tabs['blocks'] if x['algorithm']==alg]
                        ax.scatter(dots,[y]*len(dots),color=colors[j],s=13,alpha=.23)
                        x=row['estimate']
                        ax.errorbar(x,y,xerr=[[x-row['lo']],[row['hi']-x]],color=colors[j],
                            fmt='o',capsize=5,lw=2,ms=6,label=alg if k==0 else None)
                ax.axvline(0,color='#476073',ls='--')
                ax.set_yticks([1.88,.88,-.12],['Repeat / zero','3 IRQ / zero','12 IRQ / zero'])
                ax.set_ylim(-.7,2.4)
                ax.set_title('1 KiB xtest   |   24 paired blocks per comparison',loc='left')
                ax.set_xlabel('Change in mean latency (%)    •    dots = blocks, bars = median and 95% bootstrap CI')
                ax.legend(frameon=False,loc='upper right',ncol=2)
            else:
                series=[]
                for alg in COMMANDS:
                    p=[x for x in tabs['events'] if x['algorithm']==alg]
                    series.append([len(p),sum(x['t0_region']=='syscall' for x in p),
                                   sum(x['same_syscall'] for x in p)])
                e=tabs['pta_events']
                series.append([len(e),sum(x['t0_region']=='provider' for x in e),sum(x['same_provider'] for x in e)])
                for j,(label,c) in enumerate(zip(['All IRQ45','Pulse in window','Trap and return in one window'],
                                                  ['#ccdbe4',colors[0],colors[1]])):
                    bars=ax.barh(np.arange(3)*1.25+.23*(1-j),[s[j] for s in series],.21,label=label,color=c)
                    ax.bar_label(bars,padding=3)
                ax.set_yticks(np.arange(3)*1.25,['xtest SHA256','xtest AES-CBC','PTA SHA256'])
                ax.set_xlim(0,405)
                ax.set_title('IRQ45 timing   |   syscall windows (xtest) and provider windows (PTA)',loc='left')
                ax.set_xlabel('Events    •    the last two criteria are evaluated independently')
                ax.legend(frameon=False,ncol=3,loc='upper center',bbox_to_anchor=(.5,-.14))
            for fmt in ('png','svg'):
                fig.savefig(path/(name+'.'+fmt),dpi=180)
            pdf.savefig(fig)
            plt.close(fig)


def fmt(row):
    return f"{row['estimate']:+.2f}% [{row['lo']:+.2f}%, {row['hi']:+.2f}%]"


def chapter(t,overlap22=False):
    def comparison(alg,contrast,metric='xtest_us'):
        return next(v for v in t['contrasts'] if
                    (v['algorithm'],v['contrast'],v['metric'])==(alg,contrast,metric))
    primary=comparison('SHA256','three/zero')
    pulses=t['events']
    direct=t['pta_events']
    confirmed=sum(p['same_provider'] for p in direct)
    sha=[x for x in pulses if x['algorithm']=='SHA256']
    arrivals=sum(p['t0_region']=='syscall' for p in sha)
    traps=sum(p['t1_region']=='syscall' for p in sha)
    exclusion=''
    if overlap22:
        exclusion=(f"第 22 块的加固运行和另一镜像编译有时间重叠，主结果保留此块。仅作敏感性分析，"
                   f"去除此块时 SHA-256 的 3 次和 12 次对零中断的变化分别为 {primary['omit22']:+.2f}% "
                   f"和 {comparison('SHA256','twelve/zero')['omit22']:+.2f}%。")
    report=[f'''# E9 复测  ·  1 KiB 业务与可信侧处理

## 研究问题和主要发现

上轮 SHA-256 每 200 次调用加入 3 个安全中断，观察到 −3.62% 的时延变化，95% 区间为 [−11.93%, +2.00%]。本轮预先指定相同数据量和中断次数作为主要比较，估计为 **{fmt(primary)}**。两轮区间均包含零，不能据此主张中断使计算加速，也不能据此证明零开销。新旧镜像的插桩、配对方法与触发方式均有差异，点估计的差值不能归因于其中某一个因素。

[原始启动记录](../) · [24 个配对块](blocks.csv) · [逐组汇总](trials.csv) · [分层统计](contrasts.csv) · [图表 PDF](figures.pdf)

## 一　单实例配对测试

单 hart 南湖 QEMU。运行 24 个独立配对块，各含一个基线和一个加固启动。组间串行运行，基线与加固的先后顺序各 12 次。测量阶段 vCPU、QEMU 主线程及采集程序分别绑定到不同物理核，见 [plan.json](../plan.json)。绑核不保证独占宿主。使用独立 OP-TEE 构建和原有 xtest，数据量 1024 B，内循环 1，每种算法先独立预热 20 次。正式测试每组 200 次，排除命令准备记录。240 组共 48,000 个正式业务命令。

加固启动内，同一算法执行两个零中断对照、3 次和 12 次中断，四组的 24 种顺序各出现一次。两种算法轮换先后。每组均设置 12 个进度点，依据 OP-TEE 已完成命令计数安排操作，未注入时读一次 IRQGEN 计数器。主对照 zero 固定，repeat 只用于估计重复测量波动。每个进度点的实际完成计数及操作在对应的 raw.json 中。基线只运行零中断，用于估计配置整体差异。基线与加固的组内位置和工作量也不同。

| 业务 | 基线 µs | 加固零中断 µs | 零中断复测 µs | 3 次 µs | 12 次 µs |
|---|---:|---:|---:|---:|---:|''']
    for alg in COMMANDS:
        report.append('| '+alg+' | '+' | '.join(f"{st.median(x[a] for x in t['blocks'] if x['algorithm']==alg):.2f}" for a in ARMS)+' |')
    report.append('''
各列为 24 次 xtest 平均时延的中位数。下面先在每个块内计算 100 × (测量值 / 对照值 − 1)，再取中位数。以块为重采样单位，固定随机种子 45201224，10,000 次 Bootstrap，取 2.5% 与 97.5% 分位数。正值为时延增加。除主要比较外均为探索性结果，未校正多重比较。CSV 的 mib_s 行同样使用相对变化，正值代表吞吐量提高。

| 业务 | 比较 | xtest 时延变化及 95% 区间 | 密码系统调用时延变化及 95% 区间 |
|---|---|---:|---:|''')
    for alg in COMMANDS:
        for key,title in [('zero/base','整体加固'),('repeat/zero','重复零中断'),('three/zero','3 次 / 零'),('twelve/zero','12 次 / 零'),('twelve/three','12 次 / 3 次')]:
            report.append(f"| {alg} | {title} | {fmt(comparison(alg,key))} | {fmt(comparison(alg,key,'syscall_us'))} |")
    report.append(f'''
![配对结果](paired.png)

主要比较的 24 对中有 {primary['lower_count']} 对时延降低。零中断重复测量也存在波动。{exclusion}本轮不据小幅负变化推断硬件加速。

## 二　中断到达和实际执行的区别

使用 10 MHz 客体时基，单独记录 [OP-TEE 命令和密码系统调用](commands.csv)。T0 是设备发出脉冲的时刻，T1 是外部陷入，T2 是 PLIC 领取，T6 是返回边界。时间区间左闭右开。系统调用覆盖 hash_final 或 cipher_update 的入口到返回，包含其软件处理。命令窗口从 tee_ta_invoke_command 调用前到返回后，期间可能包含暂停。仅从这些时间戳不能判断每个周期的执行域。

| 业务 | 中断数 | T0 在命令内 | T0 在密码系统调用内 | T1 在密码系统调用内 | T1 与 T6 同在一次密码系统调用内 |
|---|---:|---:|---:|---:|---:|''')
    for alg in COMMANDS:
        g=[x for x in t['overlap'] if x['algorithm']==alg]
        report.append('| '+alg+' | '+' | '.join(str(sum(x[k] for x in g)) for k in
                     ['n','inside_command','arrival_in_syscall','trap_in_syscall','same_syscall'])+' |')
    report.append(f'''
SHA-256 的 {arrivals} 个脉冲落在该系统调用期间，实际陷入落在系统调用内的有 {traps} 个。两种算法合计 {len(pulses)} 次中断中，{sum(x['ctx']==0 for x in pulses)} 次由 M Context 在 WS=0 领取。[中断轨迹](events.csv)区分了设备到达与处理。该结果支持业务运行窗口的时延比较，不能将 xtest 总时延变化直接解释成密码算法本身的耗时变化。

## 三　独立的可信侧 SHA-256 对照

另建仅供测试的 PTA 镜像。沿用 v2 workload 的本地中断配置，在可信侧开启 IRQ45，执行 12 次独立启动。每次按平衡顺序运行 0、3、12 个脉冲。每组先预热 20 次，然后固定计算 2,048 次，每次对 1 KiB 零数据执行 SHA-256 初始化、更新和终结，时间窗不计输出比较。参考摘要由宿主 hashlib 独立生成。逐次比较摘要，73,728 次正式运算未观测到错误。B 组的用户态 xtest 与此处的内核 PTA 使用不同路径和事件密度，分别统计。

180 个中断均经可信 S Context 领取。其中 **{confirmed} 个**的陷入和返回都在同一 SHA-256 提供程序调用窗口内，{sum(p['same_provider'] and p['t0_region']=='provider' and p['t0_index']==p['t1_index'] for p in direct)} 个从设备发出到返回均在同一窗口内。其余全部保留在组级统计中。这里只能定位到提供程序调用，不能确定中断发生在哪条指令上。

| 比较 | 每次工作负载均摊时间变化及 95% 区间 | 提供程序平均时延变化及 95% 区间 |
|---|---:|---:|''')
    for dose in (3,12):
        report.append(f"| {dose} 次 / 零 | "+' | '.join(fmt(x) for x in t['pta_contrasts'] if x['contrast']==f'{dose}/0')+' |')
    report.append('''
![两个观测窗口](overlap.png)

[PTA 分组结果](pta.csv) · [PTA 逐中断记录](pta_events.csv) · [复现方法](../../../../docs/e9_followup.md)

通过表示实验记录、时序、归属、返回状态和对应结果校验满足判据。性能无预设通过阈值。结果仅适用于当前单 hart 模拟平台，不覆盖真实芯片、多核或所有工作负载。
''')
    return '\n'.join(report)


def inventory(out):
    return {str(p.relative_to(out)):sha(p) for p in sorted(out.rglob('*'))
            if p.is_file() and p.relative_to(out).parts[0]!='report'}


def publish(out,verify):
    dest=out/'report'
    inputs=inventory(out)
    if verify or dest.exists():
        require(json.loads((dest/'sources.json').read_text())==inputs,'raw evidence changed')
    t=summarize(out)
    # Compare the two independently computed forms of the paired percentages.
    for row in t['contrasts']:
        a,b=row['contrast'].split('/')
        if row['metric']=='xtest_us' and b=='zero':
            vals=[v[a+'_pct'] for v in t['blocks'] if v['algorithm']==row['algorithm']]
            require(abs(st.median(vals)-row['estimate'])<1e-9,'paired replay')
    files={name+'.csv':as_csv(values) for name,values in t.items()}
    # The recorded compile.json / build.log mtimes for the 2026-12-24
    # secondary build. Never attribute this host activity to a later rerun.
    boot=json.loads((out/'22-hardened/raw.json').read_text())
    overlap=boot['started']<1798100781.7608957 and boot['ended']>1798100776.1358144
    files['report.md']=chapter(t,overlap).encode()
    if verify:
        for name,expected in files.items():
            require((dest/name).read_bytes()==expected,'derived output changed '+name)
        for name,digest in json.loads((dest/'outputs.json').read_text()).items():
            require(sha(dest/name)==digest,'published file changed '+name)
    else:
        dest.mkdir(exist_ok=True)
        put(dest/'sources.json',inputs)
        for name,content in files.items():
            (dest/name).write_bytes(content)
        plot(t,dest)
        put(dest/'validation.json',dict(result='PASS',xtest_boots=48,pta_boots=12,
             records={name:len(rows) for name,rows in t.items()}))
        put(dest/'outputs.json',{p.name:sha(p) for p in sorted(dest.iterdir())
                                if p.is_file() and p.name!='outputs.json'})
    print('Verified 24 xtest blocks, 12 PTA boots and 900 IRQ45 events',dest)
