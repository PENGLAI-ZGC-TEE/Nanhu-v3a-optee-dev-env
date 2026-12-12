#!/usr/bin/env python3
"""Positive-path, single-hart Nanhu QEMU paper experiments.

No isolation probe, baseline firmware, or raw guest secure MMIO command is
reachable through this workflow. Old research commands remain independent.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import zlib

import pexpect
from irq_provenance import (ROOT, fresh_directory, provenance, save_images,
                            sha256, timestamps, write_json)
from prepare_irq_security_profiles import generate, REGIONS
from secure_irq_log import parse_sample

PYTHON = '/usr/bin/python3'
PROFILE = 'paper-positive-v1'
EXCLUDED = {'nanhu_irq_attack', 'nanhu_irq_isolation', 'nanhu_irq_security'}
REGRESSION = ('ree-trigger-ns44', 'trigger-sec', 'trigger-ns')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def allowed_command(cmd):
    if cmd in ['nanhu_irq_test '+x for x in REGRESSION]:
        return True
    match = re.fullmatch(r'nanhu_irq_demo (ree-fixture|tee) (\d+) (\d+)', cmd)
    if not match:
        return False
    mode, n, size = match[1], int(match[2]), int(match[3])
    return (1 <= n <= 128 and size in (0, 64, 256, 1024)) or (mode, n, size) in (
        ('ree-fixture', 129, 64), ('tee', 8, 1025), ('tee', 0, 0))


def validate_business(output, mode, n, size):
    match = re.search(r'DEMO_RESULT[^\r\n]*', output)
    require(match is not None, 'Missing business result')
    result = dict(re.findall(r'(\w+)=(\S+)', match[0]))
    require(result.get('result') == 'OK' and result.get('mode') == mode and
            result.get('errors') == result.get('secure_errors') == '0', 'Business result failed')
    require(int(result['events']) == int(result['expected']) == n and int(result['bytes']) == size,
            'Business count/size mismatch')
    sample_lines = [line for line in output.splitlines() if line.startswith('SAMPLE,'+mode+',')]
    require(len(sample_lines) == n, 'Missing samples')
    for index, line in enumerate(sample_lines):
        m, v, _ = parse_sample(line, f'event {index}')
        b, i, t, monitor, h, w, resume, seq, crc, origin = v
        require(m == mode and b == size and i == index and seq == index+1,
                'Invalid sequence/size')
        require(origin == (1 if mode == 'ree' else 2) and t <= h <= w <= resume,
                'Invalid origin or timestamp order')
        require((t <= monitor <= h) if mode == 'ree' else monitor == 0, 'Invalid monitor stamp')
        require(crc == zlib.crc32(bytes((seq*131+j*17+0x5a)&255 for j in range(size))), 'CRC mismatch')
    require(result['credential_before'] == '1', 'Initial credential absent')
    if mode == 'ree':
        require(result['credential_after'] == '0' and result['erased_bytes'] == '32' and
                'PROTECTED_USE before=allowed after=denied status=0xffff0001' in output,
                'Credential revocation failed')
    else:
        bg = 7
        for k in range(n):
            for j in range(128): bg = (bg*6364136223846793005+k+j+1)&((1<<64)-1)
        require(result['credential_after'] == '1' and result['erased_bytes'] == '0' and
                result['background_ok'] == '1' and int(result['background']) == int(result['reference']) == bg,
                'Trusted computation did not resume correctly')
        require('PROTECTED_USE before=allowed after=allowed status=0' in output, 'Protected operation failed')


def command(args, log, cwd=ROOT):
    args = list(map(str, args))
    log.write('\nCOMMAND '+json.dumps(args)+'\n'); log.flush()
    subprocess.run(args, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, check=True)


def build(out, jobs):
    out = fresh_directory(out)
    evidence = {'profile': PROFILE, 'provenance': provenance(), 'result': 'FAIL'}
    try:
        with (out/'build.log').open('w') as log:
            tree = out/'rootfs'
            shutil.copytree(ROOT/'rootfs', tree, symlinks=True,
                            ignore=lambda d, names: EXCLUDED.intersection(names))
            for name, source, includes in (
                ('nanhu_irq_demo', 'host/nanhu_irq_demo/nanhu_irq_demo.c',
                 ['-Ihost/nanhu_irq_test', '-Ioptee_os/lib/libutee/include']),
                ('nanhu_irq_test', 'host/nanhu_irq_test/nanhu_irq_test.c',
                 ['-Ihost/nanhu_irq_test'])):
                command(['riscv64-linux-gnu-gcc', '-O2', '-g', '-Wall', '-Wextra',
                         '-Werror', *includes, source, '-o', tree/'usr/bin'/name,
                         '-L'+str(tree/'usr/lib'), '-Wl,-rpath-link,'+str(tree/'usr/lib'),
                         '-lteec'], log)
            entries = subprocess.check_output(['find', '.', '-print0'], cwd=tree)
            (out/'rootfs-files.txt').write_text(entries.decode().replace('\0', '\n'))
            with (out/'rootfs.cpio').open('wb') as archive:
                subprocess.run(['cpio', '--null', '-o', '-H', 'newc', '--owner=0:0'],
                               input=entries, cwd=tree, stdout=archive, stderr=log, check=True)
            source = generate((ROOT/'config/nanhu-v3a.dts').read_text(), True)
            needle = 'riscv,secure-irqs = <41 43 45>;'
            require(source.count(needle) == 1, 'Unexpected DTS template')
            source = source.replace(needle, needle+'\n\t\t\tnanhu,secure-irq-quiet;')
            (out/'nanhu.dts').write_text(source)
            command(['dtc', '-I', 'dts', '-O', 'dtb', '-o', out/'nanhu.dtb', out/'nanhu.dts'], log)
            common = [f'NPROC={jobs}', 'PYTHON3='+PYTHON]
            command(['make', 'qemu', *common], log)
            command(['make', 'optee_os', *common, f'optee_os_builddir={out}/optee',
                     'CFG_NANHU_IRQ_SECURITY_TEST=n'], log)
            kernel = out/'linux'; kernel.mkdir()
            shutil.copy2(ROOT/'build/linux/.config', kernel/'.config')
            command(['linux/scripts/config', '--file', kernel/'.config', '--disable',
                     'NANHU_IRQ_SECURITY_TEST', '--set-str', 'INITRAMFS_SOURCE', out/'rootfs.cpio'], log)
            kargs = ['make', '-C', 'linux', f'O={kernel}', 'ARCH=riscv',
                     'CROSS_COMPILE=riscv64-linux-gnu-']
            command([*kargs, 'olddefconfig'], log)
            command([*kargs, f'-j{jobs}', 'Image'], log)
            command(['make', 'opensbi-jump', *common, f'dtb_file={out}/nanhu.dtb',
                     f'opensbi_builddir={out}/opensbi', 'platform-cflags-y=', 'V=1'], log)
            audit = out/'audit'; audit.mkdir()
            inputs = {'linux.config': kernel/'.config', 'optee.conf': out/'optee/conf.mk',
                      'mpxy.c': ROOT/'opensbi/lib/utils/mpxy/fdt_mpxy_opteed.c',
                      'plic.c': ROOT/'opensbi/lib/utils/irqchip/fdt_irqchip_plic.c',
                      'rootfs-files.txt': out/'rootfs-files.txt'}
            for name, path in inputs.items():
                shutil.copy2(path, audit/name)
            log.flush()
            compiler_lines = [line for line in (out/'build.log').read_text().splitlines()
                              if 'gcc ' in line and 'fdt_mpxy_opteed.c' in line and ' -c ' in line]
            require(bool(compiler_lines), 'Missing OpenSBI compiler command evidence')
            (audit/'opensbi-commands.txt').write_text('\n'.join(compiler_lines))
            evidence['audit'] = {p.name: {'path': str(p), 'sha256': sha256(p)}
                                 for p in audit.iterdir()}
            evidence['rootfs_sha256'] = sha256(out/'rootfs.cpio')
            evidence['result'] = 'PASS'
            save_images({'qemu': ROOT/'build/qemu/qemu-system-riscv64',
                         'firmware': out/'opensbi/platform/generic/firmware/fw_jump.bin',
                         'tee': out/'optee/core/tee.bin',
                         'linux': kernel/'arch/riscv/boot/Image', 'dtb': out/'nanhu.dtb'}, out, evidence)
    except Exception as exc:
        evidence['error'] = str(exc)
        write_json(out/'build-failure.json', evidence)
        raise
    return out/'manifest.json'


def load_build(path):
    data = json.loads(Path(path).read_text())
    require(data.get('profile') == PROFILE and data.get('result') == 'PASS',
            'Use a completed paper-positive build')
    require(set(data['images']) == {'qemu', 'firmware', 'tee', 'linux', 'dtb'}, 'Incomplete images')
    for item in list(data['images'].values()) + list(data['audit'].values()):
        require(sha256(item['path']) == item['sha256'], 'Evidence hash mismatch: '+item['path'])
    return data


def config_check(manifest, out):
    out = fresh_directory(out)
    result = {'result': 'FAIL', 'scope': 'static configuration and code evidence only',
              'provenance': provenance(), 'checks': {}}
    try:
        data = load_build(manifest)
        dtb = data['images']['dtb']['path']
        def cells(node, prop):
            return [int(x, 16) for x in subprocess.check_output(
                ['fdtget', '-t', 'x', dtb, node, prop], text=True).split()]
        prefix = '/chosen/opensbi-domains/'
        values = cells(prefix+'untrusted-domain', 'regions')
        perms = dict(zip(values[::2], values[1::2]))
        for name, base, order in [(n, b, o) for n, b, o, _ in REGIONS] + [('tmem', 0x81000000, 24)]:
            node = prefix+name
            require(cells(node, 'base') == [0, base] and cells(node, 'order') == [order]
                    and perms[cells(node, 'phandle')[0]] == 0, 'Region mismatch: '+name)
            result['checks'][name] = 'declared S/U access denied'
        def audit(name):
            return Path(data['audit'][name]['path']).read_text()
        require('CONFIG_NANHU_IRQ_SECURITY_TEST=y' not in audit('linux.config') and
                'CONFIG_NANHU_IRQ_SECURITY_TEST=m' not in audit('linux.config'), 'Probe driver enabled')
        require('CFG_NANHU_IRQ_SECURITY_TEST=y' not in audit('optee.conf') and
                'CFG_NANHU_IRQ_SECURITY_TEST = y' not in audit('optee.conf'), 'Security test PTA enabled')
        require(not any(Path(line).name in EXCLUDED for line in audit('rootfs-files.txt').splitlines()),
                'Probe executable found in rootfs')
        require('fdt_mpxy_opteed.c' in audit('opensbi-commands.txt'), 'Missing compiler invocation')
        require(not re.search(r'-D\s*NANHU_SECURITY_BASELINE_TEST_ONLY', audit('opensbi-commands.txt')),
                'Baseline macro present in compiler commands')
        for token in ('sbi_domain_thishart_ptr() != udomain', 'sbi_domain_thishart_ptr() != tdomain',
                      'fdt_plic_secure_irq_return_valid', 'SBI_EDENIED'):
            require(token in audit('mpxy.c'), 'Missing reviewed source check: '+token)
        result['checks'].update(probe_driver='disabled', probe_programs='excluded',
                                baseline_macro='absent', direction_and_return_checks='present in source')
        result['input_manifest_sha256'] = sha256(manifest)
        result['result'] = 'PASS'
    except Exception as exc:
        result['error'] = str(exc)
    write_json(out/'verification.json', result)
    require(result['result'] == 'PASS', result.get('error', 'Configuration audit failed'))


class Guest:
    def __init__(self, manifest, out):
        self.out = out
        self.data = load_build(manifest)
        self.tmp = tempfile.TemporaryDirectory(prefix='nanhu-paper-')
        path = str(Path(self.tmp.name)/'qtest.sock')
        images = {k: v['path'] for k, v in self.data['images'].items()}
        self.cmd = [images['qemu'], '-machine', 'bosc-nanhu', '-cpu', 'bosc-nanhu',
                    '-smp', '1', '-m', '8G', '-bios', images['firmware'],
                    '-device', f"loader,file={images['tee']},addr=0x81000000",
                    '-device', f"loader,file={images['linux']},addr=0x82000000", '-nographic',
                    '-nic', 'none', '-qtest', f'unix:{path},server=on,wait=off',
                    '-qtest-log', str(out/'qtest.log')]
        self.serial = (out/'serial.log').open('w')
        self.child = pexpect.spawn(self.cmd[0], self.cmd[1:], cwd=str(ROOT),
                                   encoding='utf-8', codec_errors='replace', timeout=90, maxread=65536)
        self.child.delaybeforesend = 0
        self.child.logfile_read = self.serial
        self.sock = None
        try:
            self.child.expect('buildroot login:'); self.child.sendline('root'); self.child.expect('# ')
            self.child.sendline('stty -echo'); self.child.expect('# ')
            self.sock = socket.socket(socket.AF_UNIX); self.sock.settimeout(3); self.sock.connect(path)
            self.reader = self.sock.makefile('rb')
        except Exception:
            self.close(); raise

    def inject(self, sequence):
        require(1 <= sequence <= 128, 'Fixture only accepts normal bounded sequences')
        self.sock.sendall(f'writel 0x30003000 {(sequence << 1) | 1:#x}\n'.encode())
        require(self.reader.readline().decode().strip().startswith('OK'), 'Fixture rejected event')

    def run(self, cmd, events=0, expected=0):
        # Only fixed templates selected by the runner are accepted here.
        require(allowed_command(cmd), 'Command is not on the positive-path allowlist')
        self.child.sendline(cmd+'; echo __PAPER_DONE__$?')
        chunks = []
        if events:
            for seq in range(1, events + 1):
                self.child.expect(r'FIXTURE_READY (\d+)\r*\n', timeout=3)
                chunks.extend([self.child.before, self.child.after])
                require(int(self.child.match[1]) == seq, 'Fixture sequence mismatch')
                self.inject(seq)
                self.child.sendline('')
                self.child.expect(r'FIXTURE_ACK (\d+)\r*\n', timeout=3)
                chunks.extend([self.child.before, self.child.after])
                require(int(self.child.match[1]) == seq, 'Missing event completion')
        self.child.expect(r'__PAPER_DONE__(\d+)', timeout=8)
        chunks.append(self.child.before)
        rc = int(self.child.match[1]); self.child.expect('# ')
        require(rc == expected, f'{cmd}: exit {rc}, expected {expected}')
        return ''.join(chunks), rc

    def close(self):
        self.child.close(force=True)
        if self.sock is not None:
            if hasattr(self, 'reader'): self.reader.close()
            self.sock.close()
        self.serial.close(); self.tmp.cleanup()


def runs(manifest, out, kind):
    out = fresh_directory(out)
    meta = dict(provenance=provenance(), result='FAIL', runs=[], samples=128, repeats=5,
                sizes='0,64,256,1024', timebase_hz=10000000, icount=False,
                smoke=kind == 'smoke', boundary=kind == 'boundary',
                measurement_clock='QEMU guest rdtime',
                timing_definitions={'ree': 'guest readiness through host fixture to guest resume; includes serial/host scheduling',
                                    'tee': 'guest internal trigger through native interrupt to computation resume'})
    guest = None
    try:
        guest = Guest(manifest, out)
        meta.update(command=guest.cmd, artifacts=guest.data['images'], input_manifest_sha256=sha256(manifest))
        todo = []
        if kind == 'performance':
            for rep in range(5):
                for size in (0, 64, 256, 1024):
                    for mode in (['ree', 'tee'] if rep % 2 == 0 else ['tee', 'ree']):
                        todo.append((f'r{rep:02}_{mode}_{size}', mode, 128, size, 0))
        elif kind == 'smoke':
            todo = [('smoke_ree', 'ree', 1, 64, 0), ('smoke_tee', 'tee', 8, 64, 0)]
        elif kind == 'boundary':
            todo = [(f'boundary_{m}_{n}', m, n, b, 0) for m in ('ree', 'tee')
                    for n, b in ((1, 0), (128, 1024))]
            todo += [('invalid_count', 'ree', 129, 64, 2), ('invalid_bytes', 'tee', 8, 1025, 2),
                     ('invalid_zero', 'tee', 0, 0, 1)]
        for ident, mode, n, size, rc in todo:
            cmd = f"nanhu_irq_demo {'ree-fixture' if mode == 'ree' else 'tee'} {n} {size}"
            output, actual = guest.run(cmd, n if mode == 'ree' and not rc else 0, rc)
            if not rc:
                validate_business(output, mode, n, size)
            meta['runs'].append({'id': ident, 'command': cmd, 'exit_code': actual, 'expected_exit': rc})
            (out/f'{len(meta["runs"]):02}_{ident}.log').write_text(output)
            print(ident, 'OK', flush=True)
        if kind == 'smoke':
            # REE secure world transition is covered above using the fixture;
            # the legacy direct secure MMIO command is deliberately not run.
            for name in REGRESSION:
                cmd = 'nanhu_irq_test '+name
                output, rc = guest.run(cmd)
                marker = {'ree-trigger-ns44': '[ree-plic] eoi cpu=0 hwirq=44',
                          'trigger-sec': '[optee-test] trigger trigger-sec end',
                          'trigger-ns': '[optee-test] trigger trigger-ns end'}[name]
                require(marker in output, 'Missing regression handler/completion evidence: '+name)
                meta['runs'].append({'id': name, 'command': cmd, 'exit_code': rc})
                (out/f'{len(meta["runs"]):02}_{name}.log').write_text(output)
                print(name, 'OK', flush=True)
            meta['regression_scope'] = 'REE secure uses fixture demo; legacy TEE paths may poll/claim; no async claim inferred'
        meta['result'] = 'PASS'
    except Exception as exc:
        meta['error'] = str(exc)
        raise
    finally:
        if guest: guest.close()
        meta['finished'] = timestamps()
        write_json(out/'manifest.json', meta)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=['build', 'demo', 'config-check', 'bench', 'report', 'all'])
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--build-dir', type=Path, default=ROOT/'build/irq-paper-build')
    p.add_argument('--input', type=Path)
    p.add_argument('--jobs', type=int, default=8)
    a = p.parse_args()
    require(1 <= a.jobs, 'jobs must be positive')
    out = a.out.resolve(); bdir = a.build_dir.resolve()
    if a.stage == 'build':
        build(out, min(a.jobs, 16)); return 0
    if a.stage == 'report':
        from irq_paper_report import report
        return int(not report((a.input or out).resolve(), out))
    out = fresh_directory(out)
    summary = {'provenance': provenance(), 'stage': a.stage, 'result': 'FAIL'}
    try:
        manifest = build(out/'build', min(a.jobs, 16)) if a.stage == 'all' else bdir/'manifest.json'
        config_check(manifest, out/'config-check')
        if a.stage in ('all', 'demo'):
            runs(manifest, out/'smoke', 'smoke')
            runs(manifest, out/'boundary', 'boundary')
        if a.stage in ('all', 'bench'):
            runs(manifest, out/'performance', 'performance')
            with (out/'analysis.log').open('w') as log:
                command([PYTHON, 'scripts/analyze_secure_irq_demos.py', out/'performance',
                         '--out', out/'analysis', '--no-plots'], log)
        summary['result'] = 'PASS'
    except Exception as exc:
        summary['error'] = str(exc)
        print(str(exc), file=sys.stderr)
    finally:
        summary['finished'] = timestamps()
        write_json(out/'run.json', summary)
        if a.stage == 'all':
            from irq_paper_report import report
            try:
                require(report(out, out/'report'), 'Paper report has incomplete evidence')
            except Exception as exc:
                summary['result'] = 'FAIL'
                summary['report_error'] = str(exc)
                write_json(out/'run.json', summary)
                print(str(exc), file=sys.stderr)
    return int(summary['result'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
