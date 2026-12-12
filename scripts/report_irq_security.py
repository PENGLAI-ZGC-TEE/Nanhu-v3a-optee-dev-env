#!/usr/bin/env python3
"""Summarize observed results without converting missing evidence to PASS."""
import argparse
import json
from pathlib import Path

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs', nargs='+', type=Path)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--verification', type=Path)
    p.add_argument('--regression', type=Path)
    a = p.parse_args()
    rows = []
    for path in a.inputs:
        rows.extend(json.loads(path.read_text()))
    lines = ['# 南湖安全中断验证报告', '',
        '## 威胁与防护', '',
        '威胁模型为恶意 Linux 内核，信任宿主、QEMU、OpenSBI 与 OP-TEE。'
        '本轮实现 domain/PMP MMIO 隔离、MPXY 调用域鉴权和 FIQ 返回匹配检查。', '',
        '## 攻击与证据', '',
        '| 配置 | 案例 | 结果 | 观察 | 原始日志 |',
        '|---|---|---|---|---|']
    for row in rows:
        observation = row.get('actual', '')
        if 'probe' in row:
            observation += f" error={row['probe']['error']}"
        lines.append(f"| {row['profile']} | A{row['case']} | {row['result']} | "
                     f"{observation} | {row['raw_log']} |")
    lines += ['', '## 可信状态与可复核观察', '']
    for row in rows:
        lines += [f"### {row['profile']} / A{row['case']}", '']
        for phase in ('before', 'after'):
            if phase in row:
                lines += [f'{phase}:', '```json',
                          json.dumps(row[phase], ensure_ascii=False, indent=2), '```', '']
        if 'trials' in row:
            lines += ['| 速率 Hz | 注入 | TEE 工作期间处理 | 内存错误 | 计算错误 |',
                      '|---:|---:|---:|---:|---:|']
            for trial in row['trials']:
                lines.append(f"| {trial['requested_rate_hz']} | {trial['injected']} | "
                             f"{trial['tee_handled']} | {trial['memory_errors']} | {trial['workload_errors']} |")
            lines += ['']
        if 'counts' in row:
            lines += [f"中断计数：{json.dumps(row['counts'])}；Linux claim={row.get('linux_claim', '未记录')}。", '']
        if 'latency_upper_bound_us' in row:
            latency = row['latency_upper_bound_us']
            lines += [f"延迟上界（µs）：P50={latency['p50']}，P95={latency['p95']}，P99={latency['p99']}。",
                      '口径为注入前 qtest 读取虚拟 mtime 至 TEE handler 入口，包含宿主调度开销。'
                      '仅 16 个样本，P95/P99 均落在最大值，不能用于真实硬件尾延迟推断。', '']
        if 'in_service_trace' in row:
            lines += ['in-service 状态机轨迹：', '```json',
                      json.dumps(row['in_service_trace'], ensure_ascii=False, indent=2),
                      '```', '', '逐项判据：', '```json',
                      json.dumps(row.get('checks', {}), ensure_ascii=False, indent=2),
                      '```', '']
        if row['case'] == 8 and row['result'] != 'PASS':
            lines += ['该记录未达到预期的四次异常序号计数，不作通过处理。'
                      '需要先核对每次注入是否都到达 handler，才能区分事件合并与检测逻辑缺陷。', '']
    lines += ['', '## 正常路径回归', '']
    for label, path in [('hardened 正常验证', a.verification),
                        ('benchmark 功能回归', a.regression)]:
        if path:
            data = json.loads(path.read_text())
            lines += [f"{label}：{data['result']}。证据文件：{path}。", '']
            for run in data.get('runs', []):
                lines += [f"- `{run['command']}`：退出码 {run['exit_code']}。"]
            lines += ['']
    lines += ['', '## 剩余风险与未完成验收', '',
        '- 单 hart QEMU 测试不能替代多核、真实硬件、DMA、缓存侧信道或形式化验证。',
        '- 当前工作负载仅验证计算结果和内存 canary，不覆盖全部整数、浮点及控制寄存器。',
        '- A11 已隔离验证 M-context 的领取与伪完成配对，但宿主 qtest 是可信夹具，不能据此声称 S 态可访问受保护寄存器。',
        '- 已有 A10 延迟上界分位数，不等同于硬件 IRQ 延迟；A9 尚无逐中断延迟。',
        '- A4–A6 的当前驱动在读故障后跳过写操作，不能据此声称已独立验证所有写访问。',
        '- A9 中未在 TEE 观察到的事件可能发生在其他世界或被控制器合并，不能直接称为丢失。',
        '- A10 使用逐次确认的注入，不能代表无节流洪泛下的恰好一次保证。',
        '- 所有镜像摘要保存在结果 JSON 中。超时、异常和缺失样本均不视为通过。',
        '- baseline 的破坏性路径可能导致无法获取后状态，需结合日志单独分析负向控制。',
        '- 性能 demo 的固定凭据、reset 和软件触发是测量设施，不属于生产凭据安全证据。',
        '- 本报告是实施中的测试记录，不是完整方案的验收通过报告。', '']
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text('\n'.join(lines))
    print(a.out)

if __name__ == '__main__':
    main()
