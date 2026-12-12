#!/usr/bin/env python3
"""Build a paper-facing summary from recorded secure-IRQ experiments.

The summary is intentionally conservative: a row is PASS only when the exact
evidence needed for that claim is present.  It never treats a missing field or
an unrelated case-level PASS as proof of the paper claim.
"""
import argparse
import csv
import json
from pathlib import Path


IN_SERVICE_REQUIRED_CHECKS = (
    'initial_idle',
    'secure_source_set',
    'first_claim_matches',
    'claim_sets_in_service',
    'claim_records_irq',
    'claim_records_security',
    'second_claim_blocked',
    'second_claim_preserves_state',
    'wrong_irq_preserves_state',
    'security_mismatch_preserves_state',
    'valid_complete_clears_in_service',
    'spurious_complete_no_effect',
    'reclaim_after_complete',
    'final_complete_clears_in_service',
    'secure_source_restored',
    'trusted_state_unchanged',
)


def indexed(path):
    data = json.loads(path.read_text())
    rows = data if isinstance(data, list) else [data]
    return {int(row['case']): row for row in rows}


def unchanged(row):
    return row.get('state_unchanged') == 1


def evaluate(baseline, hardened):
    b, h = baseline, hardened
    isolation_cases = (3, 4, 5, 6)
    isolation_ok = all(
        b[n].get('actual') == 'succeed' and
        h[n].get('actual') == 'blocked' and unchanged(h[n])
        for n in isolation_cases
    )

    claim = h[10]
    counts = claim.get('counts', {})
    injected = claim.get('injected')
    claim_ok = (claim.get('result') == 'PASS' and injected and
                claim.get('linux_claim') == 0 and
                all(counts.get(k) == injected for k in
                    ('m_claim', 'tee_handle', 'm_complete')))

    replay = h[8]
    trace = replay.get('sequence_trace', [])
    replay_ok = (replay.get('result') == 'PASS' and
                 [x.get('actual_action') for x in trace] ==
                 ['accept', 'reject', 'reject', 'reject', 'reject', 'accept'])

    flood = h[9]
    trials = flood.get('trials', [])
    flood_ok = (flood.get('result') == 'PASS' and len(trials) >= 3 and
                all(t.get('tee_handled') == t.get('injected') and
                    not t.get('memory_errors') and
                    not t.get('workload_errors') and
                    t.get('exit_code') == 0 for t in trials))

    in_service = h.get(11, {})
    in_service_checks = in_service.get('checks', {})
    in_service_ok = (in_service.get('result') == 'PASS' and
                     all(in_service_checks.get(name) is True
                         for name in IN_SERVICE_REQUIRED_CHECKS))

    return [
        {
            'id': 'E1', 'name': '中断冒领隔离',
            'claim': '安全 IRQ45 仅由 M 模式领取、TEE 处理并由 M 模式完成；Linux 未领取',
            'result': 'PASS' if claim_ok else 'INCOMPLETE',
            'evidence': (f"injected={injected}; M-claim={counts.get('m_claim')}; "
                         f"TEE-handle={counts.get('tee_handle')}; "
                         f"M-complete={counts.get('m_complete')}; "
                         f"Linux-claim={claim.get('linux_claim')}")
        },
        {
            'id': 'E2', 'name': 'REE 越权触发/配置',
            'claim': '加固配置阻断 REE 对安全触发器及 PLIC 安全寄存器的访问且可信状态不变',
            'result': 'PASS' if isolation_ok else 'INCOMPLETE',
            'evidence': '; '.join(
                f"A{n}: baseline={b[n].get('actual')}, hardened={h[n].get('actual')}, "
                f"unchanged={h[n].get('state_unchanged')}" for n in isolation_cases)
        },
        {
            'id': 'E3', 'name': '重放与乱序检测',
            'claim': '仅连续序号 1、2 被接受，重放、跳号、越界和零序号被拒绝',
            'result': 'PASS' if replay_ok else 'INCOMPLETE',
            'evidence': (json.dumps(trace, ensure_ascii=False, separators=(',', ':'))
                         if trace else '缺少逐事件送达轨迹；旧 A8 不足以形成结论')
        },
        {
            'id': 'E4', 'name': '非安全中断压力下完整性',
            'claim': 'TEE 可信工作负载与非安全 IRQ44 并发时计算结果和 canary 保持正确',
            'result': 'PASS' if flood_ok else 'INCOMPLETE',
            'evidence': '; '.join(
                f"{t.get('requested_rate_hz')}Hz: {t.get('tee_handled')}/{t.get('injected')}, "
                f"mem={t.get('memory_errors')}, compute={t.get('workload_errors')}"
                for t in trials) if trials else '缺少压力实验记录'
        },
        {
            'id': 'E5', 'name': 'PLIC in-service 状态机',
            'claim': '错误、伪造或安全属性不匹配的 complete 不能清除 in-service，只有匹配完成可释放并允许再次 claim',
            'result': 'PASS' if in_service_ok else 'INCOMPLETE',
            'evidence': (json.dumps(in_service.get('in_service_trace', []),
                                    ensure_ascii=False, separators=(',', ':'))
                         if in_service else '缺少独立 A11 in-service 实验记录')
        },
    ]


def render(rows, out, baseline_path, hardened_path, override_paths):
    out.mkdir(parents=True, exist_ok=True)
    (out / 'examples.json').write_text(
        json.dumps({'experiments': rows}, ensure_ascii=False, indent=2) + '\n')
    with (out / 'examples.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=('id', 'name', 'claim', 'result', 'evidence'))
        writer.writeheader()
        writer.writerows(rows)
    lines = [
        '# 安全中断方案：论文示例实验', '',
        '以下结论来自本地单 hart Nanhu QEMU 学术原型。攻击者模型为控制 REE/Linux，'
        '信任 QEMU、OpenSBI、OP-TEE 与宿主注入夹具。PASS 表示满足对应实验判据，'
        '不等价于形式化证明或真实硬件认证。', '',
        '| 编号 | 实验 | 判定 | 可支持的结论 |',
        '|---|---|---|---|',
    ]
    for row in rows:
        lines.append(f"| {row['id']} | {row['name']} | {row['result']} | {row['claim']} |")
    lines += ['', '## 观测证据', '']
    for row in rows:
        lines += [f"### {row['id']} {row['name']}", '', row['evidence'], '']
    lines += [
        '## 论文表述边界', '',
        '- E1 证明本次受控注入路径未被 Linux 冒领，不证明任意速率下的全局“恰好一次”。',
        '- E2 的 baseline 是负向控制；hardened 的访问故障与可信状态不变共同构成隔离证据。',
        '- E3 只有在逐次确认 6 次注入均到达后才可判定；缺少 `sequence_trace` 时保持 INCOMPLETE。',
        '- E4 只覆盖整数计算与内存 canary，不覆盖全部 GPR/FPU/CSR、多核、DMA 和物理侧信道。',
        '- E5 使用暂停 CPU 后的宿主 qtest 直接驱动 PLIC，验证的是硬件模型状态机，不是 S 态攻击路径。',
        '', '## 输入证据', '',
        f'- baseline：`{baseline_path}`',
        f'- hardened：`{hardened_path}`',
    ]
    for path in override_paths:
        lines.append(f'- 新复核覆盖记录：`{path}`')
    (out / 'examples.md').write_text('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('hardened', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--override', action='append', type=Path, default=[],
                        help='newer result JSON to overlay by case without changing old evidence')
    args = parser.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        parser.error('Output must be empty; preserve previous evidence')
    b, h = indexed(args.baseline), indexed(args.hardened)
    for path in args.override:
        for case, result in indexed(path).items():
            if result.get('profile') == 'security-baseline':
                b[case] = result
            elif result.get('profile') == 'security-hardened':
                h[case] = result
            else:
                parser.error(f'Unknown profile in override: {path}')
    missing = [n for n in range(1, 11) if n not in b or n not in h]
    if missing:
        parser.error('Missing cases: ' + ','.join(map(str, missing)))
    rows = evaluate(b, h)
    render(rows, args.out, args.baseline, args.hardened, args.override)
    print('EXAMPLE_RESULTS ' + ' '.join(
        '{}={}'.format(row['id'], row['result']) for row in rows))
    return int(any(r['result'] != 'PASS' for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
