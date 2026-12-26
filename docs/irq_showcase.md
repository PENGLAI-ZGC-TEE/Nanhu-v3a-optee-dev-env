# 南湖安全中断应用演示

在项目根目录执行。默认自动连续运行，答辩时可用逐步模式。每次均写入新的 build/showcase/run-日期-时间 目录。脚本保留原有的两个演示和论文数据。

```bash
./scripts/show_irq.sh
./scripts/show_irq.sh --step
```

需要本工作区的 ../nanhu/env.sh、build/paper-run/build、build/paper-security-v2/model01、本机 QEMU Unix 套接字权限和本地工具链。没有专用客户端镜像或 SHA 测试镜像时会尝试在新目录构建。单 hart，按顺序启动两套测试镜像，中间没有共享凭据。逐步模式在三个策略条件和第二个演示开始前等回车，不在密码运算中人为暂停。

## 第一幕　同一份测试凭据，哪种事件会使它失效？

[客户端](../host/nanhu_irq_demo/credential_show.c) 打开一次会话，仅初始化一次。先确认受保护操作返回预定值，再按顺序复查。宿主在客户机等待时发送测试脉冲，普通事件确认 Linux EOI 后再查，安全事件确认跨域返回后再查。屏幕上的上下文取自 PV2 及 Claim/Complete 对照，未通过核对时脚本报错退出。

|情形|预期领取路径|受保护操作|凭据非零字节|
|---|---|---|---|
|无额外脉冲|无目标中断|允许|32/32|
|IRQ44|S，WS=0，Linux|允许|32/32|
|IRQ45|M，WS=0，OpenSBI 转交 OP-TEE 后返回 REE|拒绝，0xffff0001|0/32|

答辩时强调，普通中断本身不会使这个测试凭据失效。可信处理程序收到模拟安全告警后，撤销标志、内存清零和后续操作权限都发生了可观测变化。这里只检查固定测试缓冲区和模拟受保护操作，未验证真实密钥所有副本或掉电后的撤销状态。

## 第二幕　中断后还能得到正确的摘要吗？

单独启动 [irqbench 测试镜像](../scripts/irqbench/pta.py)，取新启动第一批 SHA-256 工作负载。TEE 对 1 KiB 全零输入做 20 次预热及 2,048 次正式计算，逐次与独立参考摘要比较。宿主根据完成计数发 8 个 IRQ45，显示实际进度。每个中断应由可信 S 上下文在 WS=1 领取并完成。检查全部返回点的 GPR、PC、特权级、SATP、SIE 及时间顺序，核对可信事件计数和错误计数。还要求至少一次在同一提供程序调用内完成陷入和返回。

[示例输出](../build/showcase/run02/show.txt) 的第 679 次计算从 37058392 到 37059767 tick，陷入和返回分别在 37059298 和 37059709 tick。8 次中断均通过返回检查，其中 6 次满足同次调用覆盖。每次实际重叠数会变化。进度以客体完成数为准，终端显示的是参考摘要和可信侧逐次比较结果，未导出每次计算的摘要。

## 证据与复核

- [演示驱动](../scripts/irq_showcase.py) · [独立构建](../scripts/demo_build.py) · [一键入口](../scripts/show_irq.sh)
- [凭据串口](../build/showcase/run02/credential/serial.log) · [普通与安全两次路由](../build/showcase/run02/credential/events.json)
- [可信执行进度与 2048 个窗口](../build/showcase/run02/sha256/trace.json) · [8 个事件](../build/showcase/run02/sha256/events.json)
- 每个场景另存 model.json、qemu.log、qtest.log 和 command.json。观察器与串口有开销，演示只判定功能与覆盖。性能引用[六档实测](../build/irqbench/report/report.md)。

## 负开销如何解释

同一次启动内的两批业务仍在不同时间运行。测量差可分解为新增处理时间和两批其他耗时的差。若对照批恰好慢了 10 µs，新增处理需要 4 µs，总差仍是 −6 µs。这是算例，无法据此分离实测噪声来源。低负载时尤其容易出现这样的符号变化。

[敏感性复算](../build/showcase/sensitivity/report.md) 保留完整数据。按用户提出的尝试，两种算法同时移除中位数为负的 3 次档供比较。此举是看到结果后的分析，论文应同时保留完整曲线。如果只保留非负配对，连完全没有额外中断的重复测量也会出现正偏。可以按试验前确定的错误条件排除未完成、错路由、超出窗口或记录不完整的批次，不能凭符号断定批次无效。

```bash
source ../nanhu/env.sh
python3 -B scripts/irq_sensitivity.py
PYTHONPATH=scripts python3 -B -m unittest test_showcase test_irqbench test_e9 test_e95
```
