#!/usr/bin/env python3
"""Generate isolated domain DTBs; this does not certify security test results."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REGIONS = [
    ('secure_trigger', 0x30003000, 12, 'irqgen_sec2'),
    ('plic_security', 0x3c010000, 14, None),
    ('plic_m_enable', 0x3c002000, 7, None),
    ('plic_m_context', 0x3c200000, 12, None),
]


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Device-tree template changed: {old!r}')
    return text.replace(old, new, 1)


def generate(source, hardened):
    if not hardened:
        return source
    nodes = []
    for name, base, order, device in REGIONS:
        nodes.append(f'''\n\t\t\t{name}: {name} {{
                compatible = "opensbi,domain,memregion";
                base = <0x0 0x{base:08x}>;
                order = <{order}>;
                mmio;
                {f'devices = <&{device}>;' if device else ''}
            }};
''')
    source = replace_once(source, '\t\t\ttmem: tmem {',
                          ''.join(nodes) + '\t\t\ttmem: tmem {')
    for old, flags in [('regions = <&allmem 0x3f>;', '0x3f'),
                       ('regions = <&tmem 0x0>, <&allmem 0x3f>;', '0x0')]:
        extra = ', '.join(f'<&{name} {flags}>' for name, *_ in REGIONS)
        source = replace_once(source, old, old[:-1] + ', ' + extra + ';')
    source = replace_once(source, '\t\t\tbosc,secure-trigger = <&irqgen_sec>;\n', '')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'build/irq-security')
    args = parser.parse_args()
    source = (ROOT/'config/nanhu-v3a.dts').read_text()
    for profile in ('security-baseline', 'security-hardened'):
        directory = args.out/profile
        directory.mkdir(parents=True, exist_ok=True)
        dts = directory/'nanhu.dts'
        dts.write_text(generate(source, profile == 'security-hardened'))
        subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o',
                        str(directory/'nanhu.dtb'), str(dts)], check=True)
        print(directory)


if __name__ == '__main__':
    main()
