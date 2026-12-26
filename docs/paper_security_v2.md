# 南湖安全中断论文实验复现

本轮入口为 [run01 论文报告](../build/paper-security-v2/run01/report/report.md)，[逐启动复核](../build/paper-security-v2/run01/analysis/audit.csv)与[八幅图](../build/paper-security-v2/run01/report/figures.pdf)均由原始日志生成。主报告与图置于构建目录，未纳入 Git 的文件可从本地证据包恢复。原始 E1–E5 仍在 build/evidence/examples 中。

## 离线复核

在项目根目录用 Bash 运行。当前机器的交叉编译工具链、Python 环境和 fdtget 在相邻的 nanhu 目录。其他环境需要 Python 3.12、pexpect、NumPy、Matplotlib 和设备树工具。verify 仅回读文件，不启动 QEMU 或重新计算输入哈希基准。

```bash
source ../nanhu/env.sh
export MPLCONFIGDIR=/tmp/nanhu-mpl
python3 -B scripts/irq_paper_v2.py verify --out build/paper-security-v2/run01
python3 -B -m unittest discover -s scripts -p test_irq_paper_v2.py
```

结果目录中的 analysis/sources.json 记录输入校验值，analysis/outputs.json 记录派生表和成图的校验值。离线复核先核对输入、每次启动的镜像与日志，再重算统计量。独立计算还会直接从 QEMU 日志重算两个域的总时延均值、分位数，从 qtest 核对长期输入顺序，并从逐启动业务汇总重算配对结果。哈希可发现意外修改，不提供签名认证。

## 新一轮采集

保留原运行目录。使用现有 build/irq-security 两套已构建的镜像、build/qemu 的编译数据库和 Ninja 目标。首次构建需要完整开发仓库及依赖。build 在新目录内编译观测器、复制并编译测试版 OP-TEE、生成仅覆盖网络初始化的外部 cpio、编译两套固件。主仓库的 OP-TEE、OpenSBI 和 QEMU 源码保持原状。本地 qtest 和 QMP 需要 Unix socket 权限。仅在隔离的单 hart 测试平台使用这些镜像。

```bash
source ../nanhu/env.sh
export MPLCONFIGDIR=/tmp/nanhu-mpl
model=build/paper-security-v2/model02
run=build/paper-security-v2/run02
python3 scripts/irq_paper_v2.py build --out "$model"
python3 scripts/irq_paper_v2.py preflight --model "$model" --out "$run"
python3 scripts/irq_paper_v2.py all --model "$model" --out "$run"
python3 scripts/irq_paper_v2.py verify --out "$run"
```

也可依次将 all 替换为 security、context、performance、stability、report。performance 支持 --only E9-sizes 等子集。缺少任一计划批次时，报告拒绝给出整组通过结论，详情见 analysis/audit.csv。若原始目录有未完成或报错的启动，保留该目录，在新的运行目录重跑。默认 --workers 1，适合减少调度干扰。run01 采用并行采集，安全与时延用例最多 4 个批次并行，默认 xtest、存储、定长与校准的各自并发上限为 5、10、3。历史批次与新批次应分开报告。

## 如何追溯一个事件

以 E8-latency/00 为例，command.json 保存启动参数，raw.json 记录镜像、可信端快照与分阶段时刻。qtest.log 含逐次读写，qemu.log 含 PLIC claim/complete、PV2 返回观察与 PV2PMP 快照，serial.log 含可信状态及工作负载返回。一次只允许一个未确认的计时事件，按返回次序关联。E9 仅在整个测试命令前后核对事件数，不进行逐条 TA 指令归因。

| 字段 | 位置及语义 |
|---|---|
| T0 | IRQGEN 写入处理，产生脉冲之前 |
| T1 | QEMU 处理外部中断陷入的入口 |
| T2 | PLIC 记录领取上下文后 |
| T3 | OP-TEE 读取事件值后、可信事件检查开始时 |
| T4 | 可信处理状态更新后、递增观测计数之前 |
| T5 | PLIC 合法完成并清除 claimed 标记后 |
| T6 | QEMU 返回辅助函数中，实际退出 MRET 或 SRET 边界前 |

T0、T1、T2、T5、T6 源自同一 QEMU 虚拟时钟。T3、T4 由 OP-TEE 读取基于 ACLINT 的 time。统一按 10 MHz 换算，校准采样不对单次测量作常数补偿。PV2 的 GPR 掩码每一位代表同号寄存器不一致，PC、privilege、SATP、SIE 字段为 1 表示一致。PV2 不输出寄存器内容。E5 直接在停止的模型上验证状态机，单独按 qtest MMIO 读回和状态序列复核，不解释恢复后未配对的 PV2 行。

测试版内存快照 paper_v2 按 ELF 定位，前 11 个 64 位字依次为版本、T3、T4、最近序号、可信入口计数、工作负载内 IRQ44 丢弃数、联合循环数、SHA 错误、AES 错误、寄存器模式错误和工作负载活动标记。第 12 个字保留。未改变常规 OP-TEE 客户端接口。原内核中的历史探测驱动不用于新观测镜像。

## 证据和限制

- E2 动态访问仅复核原 A3–A6。新增模拟 PMP 快照只表示特定返回点的保护状态。
- E6 从 E1 派生，E7 使用 E1 和 E4。可直接查 analysis/routes.csv、context.csv 和 workload.csv。E7 不覆盖全部 CSR、FP、RVV 或跨实例泄漏。
- E8 和 E9 的实验口径不同。后者的 1,080 行是每次启动各条件汇总，不能当成 1,080 次独立实验。E9 的可信存储默认使用各自文件大小。
- E10 覆盖事件数，不覆盖数小时的持续运行。旧版消融研究的 study-04.json 在本工作区缺失，其四项回归与本次 E5 正常模型实验分开。
- 本轮首次启动在 12 月 15 日，次日追加校准和定长测试。最初 113 次启动的清单为事后整理，脚本的观测版以构建目录的源码副本为准。
