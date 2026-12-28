"""E9.5 paired callback benchmark. Never registers the reference as a device."""
import argparse
import csv
import json
import os
import random
import shlex
import subprocess as sp
from pathlib import Path
import numpy as np
from paper_v2.build import ROOT, sha, put

HERE = Path(__file__).resolve().parent
SRC = ROOT/'qemu/hw/intc/sifive_plic.c'
INC = HERE/'e95/bench.inc'
CASES = ['idle', 'pending', 'transaction']


def reference(s):
    # Share the local decoder, priority/threshold semantics and CPU output wiring.
    def section(a, b):
        assert s.count(a) == s.count(b) == 1
        return s[s.index(a):s.index(b)]
    pick = section('static uint32_t sifive_plic_claimed', 'static uint64_t sifive_plic_read')
    pick = pick.replace(section('    if (plic->irq_track[addrid].in_service)', '    for (i = 0; i < plic->bitfield_words; i++)'), '')
    # Remove both security eligibility and the secure-first tie breaker.
    pick = pick.replace('    bool best_secure = false;\n', '')
    pick = pick.replace(section('            bool secure;', '                max_irq = irq;'),
                        '            if (enabled && prio > threshold && prio > max_prio) {\n')
    read = section('static uint64_t sifive_plic_read', '            qemu_log_mask(LOG_GUEST_ERROR,\n                          "plic-mmio claim-read') + """
            if (max_irq) {
                sifive_plic_set_pending(plic, max_irq, false);
                sifive_plic_set_claimed(plic, max_irq, true);
            }
            sifive_plic_update(plic);
            return max_irq;
        }
    }
    abort();
}
"""
    write = section('static void sifive_plic_write', '                uint32_t irq = value;') + """
                sifive_plic_set_claimed(plic, value, false);
                sifive_plic_update(plic);
                return;
            }
        }
    }
    abort();
}
"""
    code = pick + read + write + section('static void sifive_plic_irq_request', 'static void sifive_plic_realize')
    for name in ['claimed','update','read','write','irq_request']:
        code = code.replace('sifive_plic_'+name, 'ref_'+name)
    assert not any(k in code for k in ['irq_track', 'allowed', 'plic_sec_src'])
    return code


def build(out):
    tree = ROOT/'build/qemu'
    entry, = [x for x in json.loads((tree/'compile_commands.json').read_text())
              if x['file'].endswith('/hw/intc/sifive_plic.c')]
    s = SRC.read_text()
    assert s.count('    return dev;') == 1
    src = out/'bench.c'
    src.write_text(
                   s.replace('    return dev;', '    bench_run(plic);\n    return dev;').replace(
                       'DeviceState *sifive_plic_create(', reference(s) + INC.read_text() + '\nDeviceState *sifive_plic_create('))
    obj = str(out/'bench.o')
    rep = {entry['file']:str(src),entry['output']:obj,entry['output']+'.d':obj+'.d'}
    cc = [rep.get(x,x) for x in shlex.split(entry['command'])] + ['-I'+str(SRC.parent)]
    link = shlex.split(sp.check_output(['ninja','-t','commands','qemu-system-riscv64'],
                                      cwd=tree, text=True).splitlines()[-1])
    link[link.index(entry['output'])] = obj
    link[link.index('qemu-system-riscv64')] = str(out/'qemu')
    put(out/'commands.json', [cc, link])
    for cmd in [cc, link]:
        sp.run(cmd, cwd=tree, check=True)


def collect(out, cpu, blocks):
    if blocks < 6 or blocks % 6:
        raise ValueError('blocks must be a positive multiple of six')
    out.mkdir(parents=True)
    build(out)
    cmd = ['taskset','-c',str(cpu),str(out/'qemu'),'-machine','bosc-nanhu',
           '-cpu','bosc-nanhu','-smp','1','-m','8G','-bios','none','-display',
           'none','-serial','none','-monitor','none','-S']
    order = [(control, first, start) for control in range(2) for first in range(2)
             for start in range(3)] * (blocks//6)
    random.Random(9501).shuffle(order)
    files = [SRC, INC, Path(__file__), out/'bench.c', out/'qemu', out/'commands.json']
    put(out/'plan.json', dict(command=cmd, order=order, primary='transaction',
        hashes={str(p.resolve().relative_to(ROOT)):sha(p) for p in files},
        host=sp.check_output(['lscpu'],text=True)))
    for i, (control, first, start) in enumerate(order):
        env = dict(os.environ, E95_START=str(start), E95_FIRST=str(first), E95_CONTROL=str(control))
        data = sp.check_output(cmd, env=env, text=True, timeout=30)
        (out/f'{i:03}.log').write_text(data)


def parse(data, control, first, start):
    lines = data.splitlines()
    if len(lines) != 6:
        raise ValueError('missing or extra samples')
    for j, line in enumerate(lines):
        tag, *parts = line.split()
        case, arm, n, cpu, wall = map(int, parts)
        if (tag != 'E95' or case != (start+j//2)%3 or n != 200000 or
                arm != (0 if control else first ^ (j%2)) or min(cpu,wall) <= 0):
            raise ValueError(line)
        yield CASES[case], (first ^ (j%2)), cpu/n, wall/n


def report(out):
    plan = json.loads((out/'plan.json').read_text())
    for name, digest in plan['hashes'].items():
        if sha(ROOT/name) != digest:
            raise ValueError('hash mismatch '+name)
    rows = []
    for i, (control, first, start) in enumerate(plan['order']):
        data = (out/f'{i:03}.log').read_text()
        pairs = {}
        for case, arm, cpu, wall in parse(data,control,first,start):
            pairs[case,arm] = cpu, wall
        for case in CASES:
            a, aw = pairs[case,0]
            b, bw = pairs[case,1]
            rows.append(dict(process=i, case=case, control=control, first=first,
                             a_ns=a,b_ns=b,a_wall_ns=aw,b_wall_ns=bw,
                             delta_ns=b-a,percent=100*(b-a)/a))
    with (out/'blocks.csv').open('w') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    lines = ['# E9.5 南湖 QEMU 普通 IRQ45 模型开销','',
             'A 为按标准规则复现的参考回调，B 为本地增强回调。AA 为参考回调重复测量。主指标为 transaction。单位为宿主线程 CPU ns/次。各列分别取中位数，方括号为按进程配对重采样的 95% 区间。','','|对照|场景|进程数|配置 A|对比配置|配对差 ns|配对变化 %|',
             '|---|---|---:|---:|---:|---:|---:|']
    rng = np.random.default_rng(9502)
    for ctrl in range(2):
        for case in CASES:
            group = [r for r in rows if r['control']==ctrl and r['case']==case]
            n = len(group)
            idx = rng.integers(n, size=(10000,n))
            cells = ['AA' if ctrl else 'AB',case,str(n)]
            for key in ['a_ns','b_ns','delta_ns','percent']:
                x = np.array([r[key] for r in group])
                cell = f'{np.median(x):.2f}'
                if key in ('delta_ns','percent'):
                    lo,hi = np.percentile(np.median(x[idx],axis=1),[2.5,97.5])
                    cell += f' [{lo:.2f}, {hi:.2f}]'
                cells.append(cell)
            lines.append('|'+'|'.join(cells)+'|')
    lines += ['', '参考回调只覆盖共同合法路径，未取得历史父提交。结果仅表示当前宿主上的模拟器成本，不代表硬件周期、跨域时延或 OP-TEE 业务开销。']
    (out/'report.md').write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['run','report'])
    parser.add_argument('out', type=Path)
    parser.add_argument('--cpu', type=int, default=23)
    parser.add_argument('--blocks', type=int, default=30)
    args = parser.parse_args()
    path = args.out.resolve()
    if args.action == 'run':
        collect(path, args.cpu, args.blocks)
    report(path)
