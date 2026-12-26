# E9 二次实验复现与读数指南

[本轮报告](../build/e9/run01/report/report.md) · [图表](../build/e9/run01/report/figures.pdf) · [原 E9 报告](../build/paper-security-v2/run01/report/report.md)

本轮收窄到上次出现负值的 1 KiB SHA-256，以 1 KiB AES-128-CBC 作为另一种工作负载。原有可信存储和其他大小的数据留在 v2。冷启动配对分析以每次运行的 xtest mean 为观测量，主比较已在 plan.json 中声明。其他比较用于解释结果。本轮不修改旧实验、常规固件、PLIC 路由或根文件系统。

## 复核现有数据

从项目根目录运行。相邻 nanhu/env.sh 提供 Python、NumPy、Matplotlib、pexpect 和交叉编译工具。离线 verify 不会启动 QEMU。代码、二进制文件和数据的哈希用于检测意外变化。汇总表、图、中文报告和逐事件日志在 build/e9/run01 目录中。

```bash
source ../nanhu/env.sh
export MPLCONFIGDIR=/tmp/nh-e9-mpl
python3 -B scripts/irq_e9.py verify --out build/e9/run01
python3 -B -m unittest discover -s scripts -p test_e9.py
```

## 重新采集

需要原有 build/paper-security-v2/model01 的 OP-TEE 测试源码副本、相应基线与加固镜像和完整交叉编译环境。选择同一 NUMA 节点的三个不同物理核，参数顺序为 QEMU 主线程、vCPU 和宿主驱动。QEMU 需要本机 Unix socket 权限。以下示例使用未占用的新目录。两种采集均单实例串行。不要同时构建或跑其他基准。

```bash
source ../nanhu/env.sh
export MPLCONFIGDIR=/tmp/nh-e9-mpl
set -e
d=build/e9
python3 -B scripts/irq_e9.py build --out "$d/model02"
python3 -B scripts/irq_e9_secure.py build --out "$d/secure02"
python3 -B scripts/irq_e9.py run --model "$d/model02" --out "$d/run02" --cpus 24 23 25
python3 -B scripts/irq_e9_secure.py run --model "$d/secure02" --out "$d/run02/secure" --cpus 24 23 25
python3 -B scripts/irq_e9.py report --out "$d/run02"
python3 -B scripts/irq_e9.py verify --out "$d/run02"
```

原始目录只允许新建。采集中断或失败时保留原目录，另建目录重跑对应阶段。报告需要完整的两组数据。

## 追溯一次业务调用

- [模型插桩](../scripts/e9/model.py)使用临时源码副本，在 OP-TEE 的 tee_ta_invoke_command 和 hash_final、cipher_update、cipher_final 外层记录时间。只记录时间、操作类型、长度和计数，不导出密码输入。每行依次为命令开始、系统调用开始、系统调用结束、命令结束、类型、字节数与调用次数。循环缓冲区容纳 512 行，每次业务命令结束后导出，按绝对计数处理回绕。
- [采集端](../scripts/e9/collect.py)通过宿主 qtest 观察已完成命令数。每组包含一条准备命令和 200 条有密码系统调用的正式命令。以含准备命令的计数 16、31、46、61、76、91、106、121、136、151、166、181 为目标。3 次组采用第 2、6、10 个目标，12 次组全部使用，其他位置读取计数器。轮询可能晚于目标，实际计数在 raw.json 的 slots 中。两个零中断组保留相同轮询和读取流程。读取和触发操作的成本可能不同。
- [独立可信侧对照](../scripts/e9/secure.py)替换独立镜像中测试 PTA 的 workload，使用 [固定 SHA-256 负载](../scripts/e9/secure.h)。每组在 2,048 次运算期间设置 12 个进度点。guest 计时只包围初始化、数据处理和终结。逐次比较已知结果。原生 IRQ 已开启。该工作负载与 xtest 用户 TA 路径、注入比例和调用开销不同。
- [原始日志复核](../scripts/e9/check.py)比对 qtest 返回缓冲区、启动亲和性、串口计数、PLIC 领取和完成、QEMU 的 PV2 返回值。PV2 的 T0/T1/T2/T5/T6 分别在设备触发前、CPU 陷入、领取记录、清除服务标记及返回指令边界取值。按 10 MHz 时基比较，窗口采用左闭右开。时间关系不直接证明特定机器指令被抢占。
- [分析脚本](../scripts/e9/report.py)分别输出业务时延、TEE 命令窗口、密码系统调用窗口、首条正式命令到末条结束的均摊时间。统计表中每条配对按块号关联，保留全部有效点。图中浅色点为独立块，实心点及横线为配对中位数与区间。原有 v2 的吞吐量列用损失比例，本次 mib_s 用吞吐量变化率，正值含义相反。
- 本次 run01 的第 22 块与另一镜像编译短暂重叠，表中 omit22 仅用于复核本轮敏感性。QEMU 插桩、宿主轮询及同机任务均可能影响结果。重复运行时仍应另行检查宿主负载。
