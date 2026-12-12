#!/usr/bin/python3
"""Build a matched QEMU/firmware/TEE/initramfs set for the IRQ demos."""
import argparse
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--jobs', type=int, default=min(os.cpu_count() or 1, 8))
p.add_argument('--python', default='/usr/bin/python3')
a = p.parse_args()
if a.jobs < 1:
    p.error('--jobs must be positive')

def run(*cmd):
    print('+', ' '.join(map(str, cmd)), flush=True)
    subprocess.run(list(map(str, cmd)), cwd=ROOT, check=True)

bench = ROOT/'build/secure_irq_demo'
bench.mkdir(parents=True, exist_ok=True)
source = (ROOT/'config/nanhu-v3a.dts').read_text()
needle = 'riscv,secure-irqs = <41 43 45>;'
if source.count(needle) != 1:
    raise SystemExit('Expected one PLIC secure IRQ configuration')
(bench/'nanhu-bench.dts').write_text(source.replace(needle, needle+'\n\t\t\tnanhu,secure-irq-quiet;'))
run('dtc', '-I', 'dts', '-O', 'dtb', '-o', bench/'nanhu-bench.dtb', bench/'nanhu-bench.dts')
opts = [f'NPROC={a.jobs}', f'PYTHON3={a.python}']
run('make', 'qemu', *opts)
run('make', 'optee_os', *opts)
run('make', '-C', 'host/nanhu_irq_demo', 'install')
# Linux embeds initramfs: repacking alone does not update the running image.
run('make', 'rootfs-pack', *opts)
run('make', 'linux', *opts)
run('make', 'opensbi-jump', *opts, f'dtb_file={bench}/nanhu-bench.dtb',
    f'opensbi_builddir={ROOT}/build/opensbi-demo')
