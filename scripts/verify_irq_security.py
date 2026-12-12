#!/usr/bin/env python3
"""Positive-path verification only: no raw MMIO, forged messages, or flood."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import pexpect

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        parser.error('Output directory must be empty')
    args.out.mkdir(parents=True, exist_ok=True)
    report = {'result': 'FAIL', 'scope': 'hardened positive-path verification'}
    child = None
    try:
        manifest = json.loads((ROOT/'build/irq-security/security-hardened/manifest.json').read_text())
        if manifest['profile'] != 'security-hardened':
            raise RuntimeError('Wrong profile')
        report['manifest'] = manifest
        images = {}
        for key, artifact in manifest['images'].items():
            path = ROOT/artifact['path']
            if hashlib.sha256(path.read_bytes()).hexdigest() != artifact['sha256']:
                raise RuntimeError('Checksum mismatch: '+key)
            images[key] = path
        # Validate the compiled tree, including the domain access flags.
        def cells(node, prop):
            return [int(x, 16) for x in subprocess.check_output(
                ['fdtget', '-t', 'x', str(images['dtb']), node, prop], text=True).split()]
        prefix = '/chosen/opensbi-domains/'
        permissions = dict(zip(*[iter(cells(prefix+'untrusted-domain', 'regions'))]*2))
        regions = [('secure_trigger', 0x30003000, 12),
                   ('plic_security', 0x3c010000, 14),
                   ('plic_m_enable', 0x3c002000, 7),
                   ('plic_m_context', 0x3c200000, 12), ('tmem', 0x81000000, 24)]
        for name, address, order in regions:
            node = prefix+name
            assert cells(node, 'base') == [0, address], name
            assert cells(node, 'order') == [order], name
            assert permissions[cells(node, 'phandle')[0]] == 0, name
        report['dtb_regions'] = 'PASS'
        command = [str(images['qemu']), '-machine', 'bosc-nanhu', '-cpu', 'bosc-nanhu',
                   '-smp', '1', '-m', '8G', '-bios', str(images['firmware']),
                   '-device', f"loader,file={images['tee']},addr=0x81000000",
                   '-device', f"loader,file={images['linux']},addr=0x82000000", '-nographic']
        report['command'] = command
        with (args.out/'serial.log').open('w') as serial:
            child = pexpect.spawn(command[0], command[1:], cwd=str(ROOT),
                                  encoding='utf-8', timeout=90)
            child.logfile_read = serial
            child.expect('buildroot login:')
            child.sendline('root'); child.expect('# ')
            child.sendline('stty -echo'); child.expect('# ')

            def status(command):
                child.sendline(command+'; echo __VERIFY_RC__$?')
                child.expect(r'__VERIFY_RC__(\d+)')
                output, rc = child.before, int(child.match.group(1))
                child.expect('# ')
                if rc:
                    raise RuntimeError('Guest command failed: '+output)
                match = re.search(r'SECURITY_STATUS (\{[^\r\n]+\})', output)
                if not match:
                    raise RuntimeError('Missing status: '+output)
                return json.loads(match.group(1))

            before = status('nanhu_irq_security status')
            repeated = status('nanhu_irq_security status')
            after = status('nanhu_irq_security workload')
            report.update(before=before, repeated=repeated, after=after)
            assert before == repeated, 'Status read changed protected state'
            assert after['workloads'] == before['workloads'] + 1
            for key in ('digest', 'events', 'unexpected_events', 'last_sequence'):
                assert after[key] == before[key], key
            assert after['memory_errors'] == after['workload_errors'] == 0
            assert after['workload_end_tick'] >= after['workload_start_tick'] + 20000000
            report['result'] = 'PASS'
    except Exception as exc:
        report['error'] = str(exc)
    finally:
        if child is not None:
            child.close(force=True)
        (args.out/'verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(report['result'], report.get('error', ''))
    return int(report['result'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
