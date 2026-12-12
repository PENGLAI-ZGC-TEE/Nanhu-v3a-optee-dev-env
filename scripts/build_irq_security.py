#!/usr/bin/env python3
"""Build isolated security test artifacts and hash every boot input."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'build/irq-security'


def run(*args):
    print('+', *args, flush=True)
    subprocess.run([str(x) for x in args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=8)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    common = [f'NPROC={args.jobs}', 'PYTHON3=/usr/bin/python3']
    run('/usr/bin/python3', 'scripts/prepare_irq_security_profiles.py')
    run('make', 'qemu', *common)
    tee = ROOT/'build/optee_os-security'
    run('make', 'optee_os', *common, f'optee_os_builddir={tee}',
        'CFG_NANHU_IRQ_SECURITY_TEST=y')
    symbols = subprocess.check_output(['riscv64-linux-gnu-nm', str(tee/'core/tee.elf')], text=True)
    addresses = [line.split()[0] for line in symbols.splitlines() if line.endswith(' canary')]
    if len(addresses) != 1:
        raise RuntimeError('Expected one security canary symbol')
    canary = int(addresses[0], 16)
    assert 0x81000000 <= canary <= 0x81fff000 and not canary % 4096
    run('make', '-C', 'host/nanhu_irq_demo', 'install')
    # Keep the benchmark initramfs and kernel image intact.
    archive = OUT/'rootfs_nopasswd.cpio'
    with archive.open('wb') as stream:
        subprocess.run(['bash', '-o', 'pipefail', '-c',
                        'find . -print0 | cpio --null -o -H newc --owner=0:0'],
                       cwd=ROOT/'rootfs', stdout=stream, check=True)
    kernel = ROOT/'build/linux-security'
    kernel.mkdir(exist_ok=True)
    if not (kernel/'.config').exists():
        shutil.copy2(ROOT/'build/linux/.config', kernel/'.config')
    run('linux/scripts/config', '--file', kernel/'.config',
        '--enable', 'NANHU_IRQ_SECURITY_TEST', '--set-str',
        'INITRAMFS_SOURCE', archive)
    run('make', '-C', 'linux', f'O={kernel}', 'ARCH=riscv',
        'CROSS_COMPILE=riscv64-linux-gnu-', 'olddefconfig')
    run('make', '-C', 'linux', f'O={kernel}', 'ARCH=riscv',
        'CROSS_COMPILE=riscv64-linux-gnu-', f'-j{args.jobs}',
        f'KCFLAGS=-DNANHU_SECURITY_CANARY=0x{canary:x}UL', 'Image')
    for profile in ('security-baseline', 'security-hardened'):
        directory = OUT/profile
        opts = ['platform-cflags-y=-DNANHU_SECURITY_BASELINE_TEST_ONLY'] if profile.endswith('baseline') else []
        run('make', 'opensbi-jump', *common, f'dtb_file={directory}/nanhu.dtb',
            f'opensbi_builddir={directory}/opensbi', *opts)
        inputs = {'qemu': ROOT/'build/qemu/qemu-system-riscv64',
                  'firmware': directory/'opensbi/platform/generic/firmware/fw_jump.bin',
                  'tee': tee/'core/tee.bin', 'linux': kernel/'arch/riscv/boot/Image',
                  'dtb': directory/'nanhu.dtb'}
        images = directory/'images'
        images.mkdir(exist_ok=True)
        manifest = {'profile': profile, 'canary_address': hex(canary), 'images': {}}
        for name, source in inputs.items():
            dest = images/name
            shutil.copy2(source, dest)
            manifest['images'][name] = {'path': str(dest.relative_to(ROOT)),
                'sha256': hashlib.sha256(dest.read_bytes()).hexdigest()}
        (directory/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')


if __name__ == '__main__':
    main()
