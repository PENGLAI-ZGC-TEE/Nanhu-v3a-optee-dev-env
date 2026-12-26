"""Generate a standalone diagnostic note with no pooling across observers."""
import csv
import json
from .build import OUT, ROOT, sha

def read(name):
    with (OUT/(name+'.csv')).open() as f:
        return list(csv.DictReader(f))

def table(header, rows):
    return '\n'.join(['|'+header+'|','|'+'---|'*(header.count('|')+1)]+['|'+'|'.join(x)+'|' for x in rows])

def generate():
    rows=[]
    names={'baseline':'B','checks':'C','hardened':'H'}
    for r in read('control01_strict'):
        if r['metric']!='xtest_us':continue
        rows.append([r['algorithm'],names[r['reference']]+' → '+names[r['test_group']],r['n'],
             *[f'{float(r[k]):.2f}' for k in ['base','test','delta','pct']],
             '[%.2f, %.2f]'%(float(r['low']),float(r['high']))])
    timing=[]
    keys={'interval_us':'相邻命令起点间隔','switches':'每间隔重配次数','pmp_us':'PMP 窗口',
          'disable_us':'停用阶段近似值','configure_us':'配置阶段近似值','flush_us':'其中直接刷新',
          'other_us':'间隔减 PMP 窗口','tee_us':'单次切入 TEE','ree_us':'单次切回 REE'}
    for r in read('run01_strict'):
        if r['metric'] in keys:
            timing.append([r['algorithm'],keys[r['metric']],*[f'{float(r[k]):.2f}' for k in ['base','test','delta']],
                '[%.2f, %.2f]'%(float(r['low_us']),float(r['high_us']))])
    late=[]
    for run in ['run01','control01']:
        blocks=sorted({r['block'] for r in read(run+'_trials') if r['late']=='1'})
        late.append(run+(' 的迟到块为 '+'、'.join(blocks) if blocks else ' 无迟到块'))
        meta=json.loads((OUT/run/'plan.json').read_text())
        for model in meta['models'].values():
            im=model['images']
            assert (ROOT/im['dtb']['path']).read_bytes() in (ROOT/im['firmware']['path']).read_bytes()
    note=f"""# E7.3-A　南湖单 hart 零注入业务的开销归因

原实验中，SHA-256 与 AES-CBC 端到端配对增幅为 9.32% 和 9.19%。本次以三配置对照检验固件检查的影响，再以独立的 QEMU 计时副本定位域切换成本。各轮独立统计。

## 1　识别两块受保护的 PLIC 接口

南湖 PLIC 基址为 0x3C000000，单 hart 配置为 MS。编号 0 对应 M，编号 1 对应 S。上下文在这里表示外部中断的目标接口。它与 OpenSBI 保存的处理器寄存器上下文是两件事。

|区域|机制|权限保护的意义|
|---|---|---|
|0x3C002000–0x3C00207F|目标 0 的中断使能位图。每个源占一位，当前 64 个编号只使用两个 32 位字。IRQ45 位于第二个字的第 13 位，位号从 0 起算|防止普通域改变 M 目标允许接收哪些源。位图同时受安全属性、WS、优先级和在服状态约束|
|0x3C200000–0x3C200FFF|目标 0 的阈值和领取、完成接口。偏移 0 为阈值，偏移 4 读为领取、写为完成|防止普通域干扰 M 目标的仲裁、领取与完成。领取操作有副作用|
|0x3C010000–0x3C013FFF|增强型 PLIC 的安全扩展区域|保护安全属性、跟踪等新增状态|

使能区步长为 0x80，上下文区步长为 0x1000，保护范围包括保留位置。M 表示中断投递目标。是否可以访问这些物理地址由域权限等机制决定。当前设备树给普通域关闭了这四个区域的权限，可信域保留权限。第四个区域是 0x30003000 的安全触发页。

## 2　相同原始 QEMU 的三配置对照

- B 沿用归档基线。C 从同一 OpenSBI 源码构建，采用正式消息检查和基线 DTB。H 沿用正式加固配置。三组均核实了固件实际嵌入的 DTB。B 和 C 的可信域、普通域区域数分别为 4、5，H 为 8、9。
- B → C 估计恢复消息检查及相应固件编译差异的影响。C → H 使用相同检查策略，改变设备树。设备树除四块区域外还改变测试设备的触发引用，因此此差值对应整组设备树变化。零注入没有驱动测试中断。
- 12 个随机化配对块覆盖三组的全部六种排列，每种排列各使用两种算法顺序。每次启动每算法预热 20 次，再执行两轮 200 次 1 KiB 业务。块内先平均两轮，再求配对差和百分比。区间按块重采样 10,000 次。每列独立取中位数。

{table('算法|对照|块数|起点 μs|终点 μs|配对差 μs|增幅 %|95% 区间 %',rows)}

只恢复固件消息检查时两项区间均跨零。维持检查开启并使用加固 DTB 后，两个算法的端到端配对增量均约 72 μs。各对照先在块内作差再取中位数，各项中位数不能相加。

## 3　独立观测 PMP 重配置

普通 OP-TEE 通信通过 OpenSBI 进入及退出目标域。两个 S 态域共用同一 hart 的 PMP 寄存器。若保留普通域原权限，可信域无法正常访问受限内存。若返回时保留可信域权限，普通域会获得不应有的访问权。当前 OpenSBI 的通用实现先停用全部 16 个槽位，再按目标域装入规则并执行 SFENCE.VMA。体系结构要求生效的访问权限正确，具体的全量重装是当前软件实现的选择。

使用原 B、H 固件和独立的 QEMU 副本。每批以 200 次正式 TA 命令开始时间构造 199 个完整间隔，按 10 MHz 时基与 QEMU 虚拟时钟对齐。每个间隔包含执行中的切换及两次命令之间的切换。起点间隔含命令间隙，与 xtest 用户端均值略有差异。

每次重配从第一次读取 PMPCFG 到 M 态 SFENCE.VMA 刷新结束计时。第 16 次停用写入之后的首次 PMPCFG 读取作为分界，所以配置函数开头的一小段也划入停用阶段。直接刷新列仅包含 PMP 配置和地址写入路径内的 tlb_flush 调用，已计入 PMP 窗口。未计入后续缓存重填。观测插桩会引入读钟及记录开销。

{table('算法|指标（除次数外均为 μs）|B|H|配对差|差值 95% 区间',timing)}

按单个往返计算，两个方向共执行 32 次停用写入。B、H 分别写 PMPADDR 9、17 次，写 PMPCFG 41、49 次。配置改变触发 18、34 次刷新，地址改变均触发 2 次刷新，合计 20、36 次。另有每次重配末尾的 SFENCE.VMA。写寄存器不一定触发刷新，只有内容发生相应改变时才进入被计数的分支。额外切换已按轨迹计入，单独的 RPC 或调度原因没有标记。

## 4　质量检查与结论边界

{'，'.join(late)}。迟到指只读进度操作在第 201 个命令提交后才执行，其中包含一次准备命令。严格统计按整个配对块剔除，另存全部数据供敏感性检查。所有数值均保留原始正负号。测量前后核验 CPU 绑定、串口、镜像散列、命令和 qtest 读回、事件计数、PMP 写入及刷新计数。零注入仅排除额外测试事件，仍有包括 IRQ40 在内的系统活动。

三组对照中也存在慢批次。例如 AES-CBC 的 02 号基线第二轮为 1,136.46 μs，05 号加固第二轮为 1,269.24 μs。两组都出现过慢样本，统计未按时延或符号删选。日志中有共同的 PLIC 初始化越界访问提示，包括 0x2008 和 0x2088。模型支持两个使能字，额外字不属于有效寄存器。未将这些提示归因于本次性能差值。

保留观测组所有 8 个块时，SHA-256 和 AES-CBC 的 PMP 增量分别为 51.45 和 53.84 μs，与严格 7 块的结果接近。计时记录中有部分 TA 命令内部也出现完整域往返，因此早期通过 xtest 减 TA 命令估计的剩余时间不能直接当作 PMP 时间。

证据支持 PMP 重配是主要可观测增量。TLB 刷新函数的直接耗时只是其中一部分。插桩与非插桩两轮不能直接相减，也无法将整个约 9% 归给某一条指令、某个 PLIC 寄存器或物理硬件。原 E7.3 中的零注入对照不等于对比两款 PLIC。

## 5　数据与复核

- [三配置对照](../build/pmpcost/control01_strict.csv) · [含全部块](../build/pmpcost/control01_all.csv)
- [观测统计](../build/pmpcost/run01_strict.csv) · [观测全部块](../build/pmpcost/run01_all.csv) · [逐批计数](../build/pmpcost/run01_trials.csv)
- [构建观测副本](../scripts/pmpcost/build.py) · [采集](../scripts/pmpcost/collect.py) · [分析](../scripts/pmpcost/report.py)

在项目根目录加载南湖环境后运行以下命令可离线复核。日志 pmp.csv 无表头，列依次为起点、阶段分界、终点、配置写次数、地址写次数、配置触发刷新次数、地址触发刷新次数、刷新耗时。时间单位为 ns。启动初始配置和业务窗口外的记录不纳入统计。

```bash
source ../nanhu/env.sh
export PYTHONPATH=scripts PYTHONDONTWRITEBYTECODE=1
python3 -m pmpcost.report run01 control01
python3 -m pmpcost.notes
```
"""
    note+="""
构建 C 使用项目原有的 opensbi-jump 目标、正式构建选项及归档的基线设备树。以下记录仅用于全新输出目录。观测副本依赖原模型链接记录、QEMU 编译目录及平台工具链。两次采集顺序执行，禁止复用已采集目录。

```bash
make opensbi-jump NPROC=8 dtb_file="$PWD/build/paper-security-v2/model01/baseline/nanhu.dtb" opensbi_builddir="$PWD/build/pmpcost/checks"
python3 -m pmpcost.build
python3 -m pmpcost.collect run01 observe
python3 -m pmpcost.collect control01 control
```
"""
    (ROOT/'docs/E73-PMP归因.md').write_text(note)

if __name__=='__main__':
    generate()
