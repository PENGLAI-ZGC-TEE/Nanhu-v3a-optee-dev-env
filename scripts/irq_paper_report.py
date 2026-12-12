"""Generate a Chinese report without promoting missing evidence to success."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from irq_provenance import ROOT, fresh_directory, sha256, write_json


def status(path):
    if not path.is_file():
        return 'NOT_RUN'
    data = json.loads(path.read_text())
    return data.get('result', data.get('status', 'UNKNOWN'))


def report(source, out):
    out = fresh_directory(out)
    records = {name: {'result': status(source/path), 'path': str(source/path)} for name, path in (
        ('配置与代码审计', 'config-check/verification.json'),
        ('业务与四场景回归', 'smoke/manifest.json'), ('边界检查', 'boundary/manifest.json'),
        ('性能采样', 'performance/manifest.json'), ('独立数据复核', 'analysis/validation.json'))}
    for row in records.values():
        if Path(row['path']).is_file(): row['sha256'] = sha256(row['path'])
    complete = all(r['result'] == 'PASS' for r in records.values())
    lines = ['# 南湖安全中断正常业务与防护机制验证', '',
             '## 研究范围与可信假设', '',
             '对象为本地单 hart Nanhu QEMU。信任宿主夹具、QEMU 模型、OpenSBI 和 OP-TEE。'
             '本轮仅执行正常事件、有限参数边界与只读配置审计；没有执行 A1–A10、越权访问、'
             '伪造完成消息、关闭鉴权的 baseline 或洪泛。', '',
             '## 实验状态与证据', '', '| 检查 | 状态 | 原始证据 |', '|---|---|---|']
    for name, row in records.items():
        relative = os.path.relpath(row['path'], out)
        lines.append(f"| {name} | {row['result']} | [{Path(row['path']).name}]({relative}) |")
    lines += ['', '完整验收：'+('通过。' if complete else '未完成或存在失败；不能认定整套验收通过。'), '',
              '## 正常业务与回归', '',
              'REE 演示等待宿主夹具产生合法 IRQ45；TEE 清零 32 字节固定测试凭据并撤销模拟操作权限。'
              '每次事件以可信侧处理计数和客体确认构成闭环，确认后才允许下一次事件。'
              'TEE 演示由可信侧触发 IRQ45，执行 CRC32/序号检查，再继续可信计算并与独立参考结果比较。', '',
              'REE 安全中断场景采用夹具演示替代旧的 REE 直接写安全设备命令。其余回归覆盖 REE 非安全中断、'
              'TEE 安全中断及 TEE 非安全中断。旧 TEE 测试存在轮询/claim 回退；非安全中断沿用既有丢弃语义，'
              '这些回归不能独立证明异步入口或向 Linux 转交。', '',
              '## 配置检查的含义', '',
              '检查编译后 DTB 的保护区域、Linux 探测驱动禁用、实验 rootfs 不包含探测程序、'
              '编译命令未定义 baseline 宏，以及对应源码中的调用域与返回匹配检查。'
              '这些是静态配置和代码证据，不等同于实测阻断所有恶意访问。', '',
              '## 性能方法与测量边界', '',
              '两条路径分别测试 0/64/256/1024 B；每组五批、每批128次，预热8次，'
              '总计5120次事件、4800个统计样本，每配置600个。轮次交替路径顺序，'
              '串口调试打印不进入业务 ISR；单次启动的批次不是独立启动重复。', '',
              'REE 起点是客体发送就绪标记前，终点是宿主注入并确认信号返回后客体恢复的采样点。'
              '其间包含串口、宿主调度和夹具协调。TEE 起点是可信侧触发前，终点是处理完成后可信计算恢复。'
              '两者只分别描述本实验路径，不能据其差值推断纯世界切换成本。', '',
              '使用10 MHz客体时钟，1 tick=0.1 μs；校验与 CLOCK_MONOTONIC 的一致性并记录读钟成本。'
              '分位数使用 (n−1)q 线性插值；保留所有非预热离群值。', '']
    analysis = source/'analysis'
    if records['独立数据复核']['result'] == 'PASS':
        validation = json.loads((analysis/'validation.json').read_text())
        if validation['raw_samples'] != 5120 or validation['analyzed_samples'] != 4800:
            raise ValueError('Unexpected paper sample counts')
        for filename in ('summary.csv', 'samples.csv', 'run_summaries.csv', 'correctness.csv',
                         'calibration.csv', 'clock_pairs.csv', 'validation.json', 'table.md'):
            shutil.copy2(analysis/filename, out/filename)
        lines += [(analysis/'table.md').read_text(), '',
                  'REE 表格“响应/总时间”对应就绪到处理/确认恢复，含宿主协调；TEE 对应客体内部触发。', '']
        plot_python = os.environ.get('IRQ_PAPER_PLOT_PYTHON', sys.executable)
        subprocess.run([plot_python, str(ROOT/'scripts/irq_paper_plots.py'), str(analysis), str(out)], check=True)
        lines += ['![分路径时延](latency.png)', '', '![分路径经验分布](cdf.png)', '']
    lines += ['## 局限性', '',
              '- 固定凭据和 reset 是测试设施，不能证明生产凭据不可恢复。',
              '- CRC32用于测试数据一致性检查，不提供密码学认证。',
              '- 计算与内存结果一致不证明全部整数/浮点寄存器已验证。',
              '- 不覆盖恶意内核下的运行时隔离、拒绝服务、多核、DMA、物理攻击和侧信道。',
              '- QEMU时延不能外推为真实南湖周期、硬件实时期限或最坏执行时间上界。',
              '- 超时、缺失样本、异常和无法核对的状态均不视为通过。', '']
    (out/'report.md').write_text('\n'.join(lines))
    write_json(out/'report.json', {'result': 'PASS' if complete else 'INCOMPLETE', 'evidence': records,
                                 'claims': ['normal business behavior', 'static configuration', 'QEMU timing only']})
    with (out/'checks.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['check', 'result', 'path'])
        writer.writeheader()
        for name, row in records.items(): writer.writerow({'check': name, 'result': row['result'], 'path': row['path']})
    return complete
