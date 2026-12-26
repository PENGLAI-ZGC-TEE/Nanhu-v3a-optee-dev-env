"""Create the Chinese chapter from checked evidence only."""
from statistics import median
from .report import interval
from .build import put


def write(dest,d,t,meta):
    def fmt(x):
        return f"{x['estimate']:.2f} [{x['low']:.2f}, {x['high']:.2f}]"
    durations=[(r['raw'][-1]['t6']-r['raw'][0]['t0'])/1e7 for r in d['E10-stability'].values()]
    times=[x for x in t['latency'] if x['stage']=='total']
    labels=['REE','TEE']
    cal={x['tag']:x for x in t['calibration']}
    diffs=[cal[f'{i:02}-1']['observed_us']-cal[f'{i:02}-0']['observed_us'] for i in range(10)]
    tests=[('E1','中断归属','四种组合各 1,000 次，未观察到 Linux 领取 IRQ45','E1-routing'),
           ('E2','访问隔离','4 个区域的 DTB、Domain 和 PMP 一致，另复核旧 A3–A6','analysis/permissions.csv'),
           ('E3','序列一致性','130 次到达，80 次接受、50 次拒绝','E3-sequence'),
           ('E4','可信计算','40 个负载窗口，1,600 个 IRQ44 在窗口内完成','E4-integrity'),
           ('E5','PLIC 状态机','10 次双源测试均保持 pending 并按序释放','E5-state-machine'),
           ('E6','跨域路由','复用 E1，4,000 条轨迹满足预期的领取和返回条件','analysis/routes.csv'),
           ('E7','整数上下文','复用 E1、E4，GPR、PC、priv、SATP、SIE 和栈检查通过','analysis/context.csv'),
           ('E8','分阶段时延','去除预热后各 2,000 个样本，另有 20 次校准启动','E8-latency'),
           ('E9','可信业务','90 次启动，1,080 条业务统计记录','analysis/business.csv'),
           ('E10','连续事件','3 × 10,000 次，300 处状态检查','E10-stability')]
    put(dest/'results.json',[dict(id=i,name=n,result='PASS',scope=s,evidence='../'+p)
         for i,n,s,p in tests]+[dict(id='E7-'+k,result='SKIP') for k in ['FP','RVV']])
    md=['''# 南湖安全 PLIC 与跨域中断的实验验证

本研究在单 hart 南湖 QEMU 平台上，将安全中断的归属、可信执行上下文以及业务耗时分开测量。研究假设宿主、设备模型、OpenSBI 和 OP-TEE 可信。宿主 qtest 提供合法外设激励及只读观测，E5 另在暂停的模型上验证寄存器状态转换。结论限于所测实现和输入。

[八幅图 PDF](figures.pdf) · [逐启动判定](../analysis/audit.csv) · [汇总数据](results.json) · [镜像清单](../manifest.json)

## 1　实验环境与对照

| 项目 | 配置或来源 |
|---|---|
| 处理器 | bosc-nanhu，1 hart，8 GiB，10 MHz 客体时间基准 |
| QEMU | 9.1.50，独立编译观测模型 |
| 固件 | OpenSBI 1.5，SBI 2.0 |
| Linux | 6.12.0-rc2，沿用安全实验内核，启动日志带 dirty 标记，以镜像哈希为准 |
| OP-TEE | 测试 PTA 版本 2，可信状态由宿主按 ELF 符号读取，原 PTA 命令 ABI 保持不变 |
| 客户端 | rootfs 中的 xtest，二进制构建路径标识 optee-test 4.3.0 |
| 统计单位 | 独立冷启动。按启动编号配对，固定种子 4520，10,000 次有放回重采样，报告百分位法 95% 区间 |

共计 163 次启动。安全实验沿用加固配置。B0 为原有基线配置，B1 为加固配置，B2 为加固配置加受控 IRQ45。三组使用相同的观测模型、TEE 和 Linux。配置差异包括 OpenSBI 编译选项及域权限。每个配对块随机排列三组，同块内业务顺序相同。多个仿真实例并行采集，宿主调度及模拟器日志成本仍会影响结果。配对区间反映本次运行的变动，未校正多重比较。

实验分类借鉴 [Arm OP-TEE 中断架构](https://optee.readthedocs.io/en/stable/architecture/core.html)，分层测时参考 [OP-TEE Benchmark Framework](https://optee.readthedocs.io/en/4.1.0/debug/benchmark.html)。本地使用独立插桩，没有移植该框架依赖的旧内核补丁。已知寄存器模式借鉴 [RISE RP022 M7](https://riscv-optee-docs-c9fea0.gitlab.io/rp022/milestone7/)。本次未在 Arm 硬件或 RISE 参考镜像执行跨平台比较。

## 2　结果总览

表中各项均通过所列判据。E6、E7 共享底层记录，事件合计时只计一次。

| 编号 | 实验与原始记录 | 本次观测 |
|---|---|---|''']
    md.extend(f'| {i} | [{n}](../{p}) | {s} |' for i,n,s,p in tests)
    md.append('''
## 3　中断隔离与跨域路径

E1 与 E6 每个启动按 REE 安全、REE 非安全、TEE 安全、TEE 非安全顺序各执行 100 次。每次返回后才发起下一事件。以 qtest 输入、PLIC 记录、陷入与返回时的上下文及可信端计数交叉验证。系统未观测到重复或遗漏。受控的逐次确认方式不覆盖并发写入和中断合并。

| 当前域 | IRQ | 领取与完成 | 处理结果 | 次数 |
|---|---:|---|---|---:|
| REE | 45 | M | 转交可信处理函数，返回 REE | 1,000 |
| REE | 44 | S，REE | Linux 领取与 EOI | 1,000 |
| TEE | 45 | S，TEE | 可信处理函数执行并恢复 | 1,000 |
| TEE | 44 | S，TEE | OP-TEE 丢弃并完成 | 1,000 |

**仅观察特权级不足以区分 Linux 和 OP-TEE。** 两者均可在 S 态执行，故同时验证 PLIC world state 和可信处理计数。TEE 对 IRQ44 的完成不能作为 Linux 收到该事件的证据。

![图1　REE 执行期间的一次 IRQ45](fig1.png)

![图2　按执行域统计领取上下文](fig2.png)

### E2　域权限和 PMP

每次 E1 启动，在首次 M 态完成并返回 REE 时读取模拟 CPU 的 16 项 PMP 配置。优先匹配项须覆盖准确的目标区间，采用 NAPOT，R/W/X 均为零。另与运行时 Domain2 日志和编译后的 DTB 核对。REE 的正常 IRQ44 和 TEE 的 IRQ45 作为正向对照。

| 区域 | 起止地址 | PMP 一致的启动数 | 历史动态证据 |
|---|---|---:|---|''')
    md.extend(f"| {r['region']} | {r['start']}–{r['end']} | {r['pmp_samples']} | {r['historical']} |" for r in t['permissions'])
    md.append('''
配置和快照覆盖 4/4 个区域。历史动态记录按区域覆盖 3/4，来自[前一版本镜像](../../../evidence/examples/report/examples.md)。A3 直接写入，A4–A6 为先读再写，返回 EFAULT 无法证明后续每个写操作都单独执行过。M context 未独立执行动态访问测试。PMP 取样仅覆盖指定时点。

### E5　中断服务状态

[查看逐步状态快照](../analysis/machine.csv)

暂停 hart 后，让 IRQ45 被领取，再使已使能且优先级高于阈值的 IRQ43 到达。忙时 claim 返回 0，IRQ43 仍 pending，IRQ45 跟踪值保持 183。完成 IRQ45 后领取到 IRQ43，跟踪值为 175。完成后在服务位清零，恢复配置并复核可信状态。该对照排除了第二次领取时没有合格候选源的解释。暂停 CPU 的 qtest 操作没有真实陷入入口，恢复时观测器产生的未配对返回记录不参与 E7 或 E8。

![图3　双源状态转换](fig3.png)

## 4　可信执行完整性

[E3 逐事件记录](../analysis/sequence.csv)覆盖 10 次启动。每次冷启动依次输入 1、1、3、65536、0、2、3、4、65535、5、6、7、8。确认 IRQGEN LAST 字段、处理次数与可信端历史。65535 在有效范围内但不连续，因而只能验证跳号拒绝。宿主指定序号，OP-TEE 维护最后合法值。未验证事件认证、跨重启持久化或单寄存器并发覆盖。

E4 每个启动按随机顺序执行 4 个 2 秒窗口。每个窗口循环执行整数递推、寄存器模式、SHA-256 已知答案与 AES-128 单块已知答案测试，结束时复核栈及 canary。按目标频率在约 1 秒内发送 IRQ44。有效重叠以设备触发和返回时刻都处于工作负载内为准，不能细分为某条密码指令恰好被中断。

| 目标 Hz | 实测 Hz 中位数 | 重叠事件 | 联合循环次数 | 发现错误 |
|---:|---:|---:|---:|---:|''')
    for hz in (0,10,50,100):
        rows=[x for x in t['workload'] if x['hz']==hz]
        md.append(f"| {hz} | {median(x['observed_hz'] for x in rows):.2f} | {sum(x['overlap'] for x in rows)} | {sum(x['loops'] for x in rows):,} | 0 |")
    md.append('''
![图4　干扰下的联合工作负载](fig4.png)

E7 用模拟器在外部中断入口保存 x1–x31，包括 ra 和 sp，并与相应 MRET/SRET 比较。另检查 PC、特权级、SATP 和 SIE。在测试 PTA 中以 s2、s3 载入固定模式并复核，不能保证每次中断均落在该短循环。上述检查覆盖 E1 的 4,000 次返回及 E4 的 1,600 次干扰，未发现不一致。FP/FCSR 与 RVV 均标记 SKIP。当前配置启用 CFG_RISCV_FPU，但 CFG_WITH_VFP 关闭，未运行社区 1045/1046。

## 5　分阶段时延

E8 每次启动依次测量两个执行域，各收集 220 次 IRQ45，分别丢弃前 20 次预热。保留后续所有离群值。T0 是设备脉冲发出前，T1 是 QEMU 外部中断陷入入口，T2 是 PLIC 记录领取，T3 和 T4 是可信事件检查内部的时间戳，T5 是 PLIC 清除在服务状态，T6 是相应返回指令的模拟边界。T1 与 OpenSBI 第一条指令之间、T6 与客体恢复后的第一条指令之间仍存在差异。T3–T4 只覆盖被插桩的可信事件逻辑。

模拟器虚拟纳秒数按 100 ns 换算，可信侧使用 10 MHz rdtime。校准组检查设备触发及领取是否落在 qtest 读时钟的包围区间，并检查各阶段单调。无原始指令级时钟同步保证。图5 使用可相加的阶段均值，图6 使用逐事件分布。

| 执行域 | N | 均值 µs | P50 | P95 | P99 | 最大值 | 每启动 P50 的中位数 [95% CI] |
|---|---:|---:|---:|---:|---:|---:|---|''')
    for w,x in enumerate(times):
        md.append(f"| {labels[w]} | {x['n']} | "+' | '.join(f'{x[k]:.2f}' for k in ['mean','median','p95','p99','maximum'])+f' | {fmt(x)} |')
    md.append(f'''
[每个测量点及边界见复现实验说明](../../../../docs/paper_security_v2.md)。两条路径经过的领取上下文、触发时所运行的工作负载都不同。上述数值不能相减得到纯世界切换时间。20 次独立校准启动中，连续 qtest 读钟的批中位数再取中位数为 {median(v['read_pair_us'] for v in cal.values()):.2f} µs。切换 QEMU 观测器后，从注入前读钟到宿主确认可信计数的配对中位数差为 {fmt(interval(diffs))} µs。该估计包含主机通信、轮询和调度，两组均保留 PTA 插桩，不能单独估计一次 rdtime 的指令代价，因此不从时延中扣除。

![图5　阶段耗时](fig5.png)

![图6　总时延分布](fig6.png)

## 6　OP-TEE 业务基准

运行 [xtest](https://github.com/OP-TEE/optee_test) 默认 benchmark 2001、2002、2011、2012 和 1001–1003。保留 2002 的原始测试编号，明确算法的 SHA-256 对照另用 --hash-perf。固定大小测试每条件先单独预热 20 次，再以 200 次外循环和 1 次内循环测量。每次启动提取 xtest 输出的平均时延。存储使用 TA 输出的毫秒计时，表内换算为微秒。更小文件的数据见原始表，受毫秒粒度影响更大。

B2 在默认基准标题出现后每 100 ms 注入一次，共 20 次。固定大小版本在测试标题后每 20 ms 注入一次，共 3 次。1,640 次均在 REE 运行时进入 M 态，包括可能的初始化、预热和业务间隙。该数据支持业务窗口比较，未证明中断与 TA 密码计算本身重叠。

下表取各组 10 次启动的时延中位数。后两列先在每个配对块计算百分比，再对 10 个比值取中位数和 95% 区间，正值代表更慢。置信区间跨零时不确定变化方向。

| 业务 | B0 µs | B1 µs | B2 µs | 加固 B1/B0 变化 % | 中断 B2/B1 变化 % |
|---|---:|---:|---:|---|---|''')
    pairs={(x['test'],x['contrast']):x for x in t['paired'] if x['metric']=='us'}
    for test in [f'{a}-{b}' for a in ('AES-CBC','SHA256') for b in (64,256,1024,4096)]+[f'benchmark_{i}' for i in (2001,2002,2011,2012)]+[f'benchmark_{i}-1048576' for i in (1001,1002,1003)]:
        a,b=pairs[test,'B1/B0'],pairs[test,'B2/B1']
        md.append(f"| {test} | {a['reference']:.2f} | {a['observed']:.2f} | {b['observed']:.2f} | {fmt(a)} | {fmt(b)} |")
    md.append(f'''
[配对结果和吞吐量损失](../analysis/paired.csv)中的 mib_s 行采用 100 × (1 − 新吞吐量 / 参照吞吐量)。存储在模拟环境中运行，启动日志对 REE 文件系统单调计数器给出警告，结果不能外推至真实防回滚存储。加固差异不能单独归因于 PLIC。

在固定数据量的八种组合中，加固相对基线的配对中位增幅介于 {min(v['estimate'] for (k,c),v in pairs.items() if c=='B1/B0' and not k.startswith('benchmark')):.2f}% 与 {max(v['estimate'] for (k,c),v in pairs.items() if c=='B1/B0' and not k.startswith('benchmark')):.2f}% 之间。加入 IRQ45 后，八种组合中有 {sum(v['low']<=0<=v['high'] for (k,c),v in pairs.items() if c=='B2/B1' and not k.startswith('benchmark'))} 种的配对区间包含零。不同负载的结果不能合并成一个固定的中断开销。

![图7　加固和业务中断开销](fig7.png)

## 7　连续事件与局限

[E10 分窗记录](../analysis/stability.csv)中每轮确认 10,000 次安全中断。三轮从首次触发到最后一次返回分别持续 {'、'.join(f'{v:.2f}' for v in durations)} 秒客体时间。每 100 次检查可信状态，序号、返回和计算检查未发现异常。这验证了连续事件下的稳定性，未覆盖长时间运行、无确认突发、多核、DMA 或真实硬件时序。

![图8　连续事件时间趋势](fig8.png)

历史 baseline A7 的 MPXY 初始化失败和 IRQ43 跨域返回异常仍独立保留，见[原始说明](../../../evidence/Nanhu-Git.md)。E5 仅证明模型在指定序列下的行为。当前构建沿用原内核，E2 使用历史动态记录，其余实验不调用旧的探测接口。初次采集的版本清单在分批运行期间补录，镜像以前述每次启动保存的 SHA-256 为准。

[原始样本含预热](../analysis/samples.csv) · [阶段统计](../analysis/latency.csv) · [校准](../analysis/calibration.csv) · [工作负载](../analysis/workload.csv) · [输入校验清单](../analysis/sources.json)
''')
    (dest/'report.md').write_text('\n'.join(md)+'\n')
