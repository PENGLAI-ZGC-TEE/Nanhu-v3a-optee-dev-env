# 第五章 E7 性能复核

[复测版 Word](第五章-安全中断机制的实验验证与性能分析-复测版.docx) · [统计结果](../build/irqcost/report/report.md) · [采集与分析代码](../scripts/irqcost/)

本轮在南湖 QEMU 单 hart 上共启动 64 次。未修改 PLIC 的判断、路由和完成逻辑。两种配置共用增强型 PLIC。早期 E7.1 只在宿主进程中复现标准语义下的合法回调，缺少原版整机对照。

|目录|如何测量|读数与解释|
|---|---|---|
|zero01|24 次启动组成 12 对。相同算法顺序、每算法预热 20 次、正式 2 × 200 次、每轮 12 个相同进度点只读。|SHA-256 增加 9.32%，AES-CBC 增加 9.19%。固件及设备树有差异，主要差值落在 TA 命令计时段外。|
|time01|8 对启动。基线只测 REE IRQ44，加固先 REE 再 TEE，域内平衡 IRQ44 和 IRQ45 的先后。|普通事件配置差 −3.67%，区间跨零。加固 REE 两类事件混测的配对增幅为 17.00%，区间也跨零。|
|isolated01|8 对加固启动，每次只测一种 REE 中断，两个源都在返回后读相同快照。|8 对均为正。IRQ45 相对 IRQ44 配对增加 143.525 μs，增幅 61.55%。T0 至 T1 配对差 107.925 μs，T1 至 T6 配对差 30.700 μs。|
|count01|8 次独立的加固启动，使用单独插桩的 QEMU，每种路径保留 800 个正式事件。|安全路径 REE 和 TEE 的总指令数中位数分别为 23,347 和 9,718。差异主要集中在 M 态。|

## 异常与结论边界

- 零注入与原有六档负载实验分开统计。01 号块加固 SHA-256 两轮分别为 1,002.00 和 829.70 μs。06 号块基线 AES-CBC 第二轮升至 1,011.11 μs，该块出现 −5.53%。两块均未剔除。每次去掉一个块后，两种业务的增幅仍为正。命令外剩余时间包含未分解的调用和计时成本，无法归因于特定安全检查。
- time01 中先测安全中断的块为 02、03、05、07，REE IRQ45 的启动 P50 在 359.95 至 380.35 μs。其余四块在 219.15 至 222.60 μs。合并事件 P50 为 245.00 μs，启动 P50 的中位数为 291.275 μs。前序事件与等待时间强相关，未确定底层原因。独立启动为发现该现象后新增的复核，不能外推为任意业务组合的固定开销。
- IRQ44 的 Linux 处理路径保留了驱动和内核日志工作，可查 linux/drivers/irqchip/irq-sifive-plic.c 的 claim 与 eoi。控制台级别统一设为 1，只减少串口输出。TEE IRQ44 为丢弃。两类中断处理语义不同，独立启动的差值包括陷入前等待和处理程序的差异。
- 单 vCPU 计数器在 TCG 生成代码中逐条计数，以 T1 和 T6 的计数快照作差，可能包含异常重执行。该读数不含宿主设备模拟指令，不能换算成硬件周期。按启动做配对百分位 bootstrap，随机种子 72603，重复 10,000 次。样本量为 8 或 12 对，区间只描述本轮配对波动。

## 校验与复现

在项目根目录执行。先校验归档，再回放。回放需要本机留存的模型和镜像。分析脚本复核计划、文件散列、绑核、进度、事件、领取和完成、返回上下文、序列、计数覆盖及时间顺序。缺失数据或不符合预定路径时停止生成统计。性能变化的正负不作为通过条件。

```bash
source ../nanhu/env.sh
export PYTHONPATH=scripts PYTHONDONTWRITEBYTECODE=1
sha256sum --check --quiet build/irqcost/report/SHA256SUMS
python3 -m irqcost.report
python3 -m unittest test_irqcost test_showcase test_irqbench test_e9 test_e95 test_irq_paper_v2
python3 build/chapter5/revised.py
```

以下为原始采集顺序，仅适用于已有 E9、paper-security-v2 模型及 QEMU 编译产物的全新结果目录。脚本拒绝复用已有目录。I/O、vCPU、驱动分别绑定宿主 CPU 24、23、25。原始数据在各启动目录的 raw.json、serial.log、qtest.log 和 qemu.log。完整数值见 report 下的 CSV。事件表包含预热行，统计时只使用 warmup 为 0 的行。

```bash
python3 -m irqcost.zero build/irqcost/zero01
python3 -m irqcost.counter
python3 -m irqcost.routes build/irqcost/time01 time 8
python3 -m irqcost.routes build/irqcost/count01 count 8
python3 -m irqcost.isolated build/irqcost/isolated01
python3 -m irqcost.report
```
