#!/usr/bin/env python3
"""Local single-hart isolation tests. Raw observations precede verdicts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import socket
import tempfile
import time
import pexpect

ROOT = Path(__file__).resolve().parents[1]


class Guest:
    def __init__(self, manifest, out):
        self.out = out
        self.temp = tempfile.TemporaryDirectory(prefix='nanhu-qtest-')
        self.sockpath = str(Path(self.temp.name)/'qtest.sock')
        self.qmppath = str(Path(self.temp.name)/'qmp.sock')
        images = {k: ROOT/v['path'] for k, v in manifest['images'].items()}
        args = ['-machine', 'bosc-nanhu', '-cpu', 'bosc-nanhu', '-smp', '1',
                '-m', '8G', '-bios', str(images['firmware']), '-device',
                f"loader,file={images['tee']},addr=0x81000000", '-device',
                f"loader,file={images['linux']},addr=0x82000000", '-nographic',
                '-qtest', f'unix:{self.sockpath},server=on,wait=off',
                '-qmp', f'unix:{self.qmppath},server=on,wait=off',
                '-qtest-log', str(out/'qtest.log'),
                '-d', 'guest_errors', '-D', str(out/'qemu.log')]
        args.extend(getattr(self, 'extra_qemu_args', ()))
        if 'overlay' in images:
            args.extend(['-device', f"loader,file={images['overlay']},addr=0x89000000"])
        (out/'command.json').write_text(json.dumps([str(images['qemu'])]+args))
        self.log = (out/'serial.log').open('w')
        self.child = pexpect.spawn(str(images['qemu']), args, encoding='utf-8',
                                  codec_errors='replace', timeout=90, maxread=65536)
        self.child.logfile_read = self.log
        self.sock = None
        self.qmp_sock = None
        self.qmp_stream = None
        self.qmp_id = 0

    def boot(self):
        self.child.expect('buildroot login:')
        self.child.sendline('root')
        self.child.expect('# ')
        self.child.sendline('stty -echo')
        self.child.expect('# ')
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(5)
        self.sock.connect(self.sockpath)
        self.reader = self.sock.makefile('rb')
        self.qmp_sock = socket.socket(socket.AF_UNIX)
        self.qmp_sock.settimeout(5)
        self.qmp_sock.connect(self.qmppath)
        self.qmp_stream = self.qmp_sock.makefile('rwb')
        greeting = json.loads(self.qmp_stream.readline())
        if 'QMP' not in greeting:
            raise RuntimeError('Missing QMP greeting')
        self.qmp('qmp_capabilities')

    def qtest(self, command):
        self.sock.sendall((command+'\n').encode())
        while True:
            line = self.reader.readline().decode().strip()
            if line.startswith('OK'):
                return line
            if not line or line.startswith('FAIL'):
                raise RuntimeError('qtest: '+line)

    def inject(self, source, sequence=1):
        address = 0x30003000 if source == 45 else 0x30002000
        self.qtest(f'writel {address:#x} {(sequence << 1) | 1:#x}')

    def readl(self, address):
        return int(self.qtest(f'readl {address:#x}').split()[1], 16)

    def writel(self, address, value):
        self.qtest(f'writel {address:#x} {value:#x}')

    def qmp(self, execute, arguments=None):
        self.qmp_id += 1
        request = {'execute': execute, 'id': self.qmp_id}
        if arguments:
            request['arguments'] = arguments
        self.qmp_stream.write((json.dumps(request) + '\n').encode())
        self.qmp_stream.flush()
        while True:
            response = json.loads(self.qmp_stream.readline())
            if response.get('id') != self.qmp_id:
                continue
            if 'error' in response:
                raise RuntimeError(f'QMP {execute}: {response["error"]}')
            return response.get('return')

    def set_running(self, running):
        self.qmp('cont' if running else 'stop')
        expected = 'running' if running else 'paused'
        deadline = time.monotonic() + 5
        while True:
            state = self.qmp('query-status')['status']
            if state == expected:
                return
            if time.monotonic() > deadline:
                raise RuntimeError(f'QMP state is {state}, expected {expected}')
            time.sleep(.01)

    def command(self, command, timeout=40):
        self.child.sendline(command+'; echo __SEC_RC__$?')
        self.child.expect(r'__SEC_RC__(\d+)', timeout=timeout)
        output = self.child.before
        if int(self.child.match.group(1)):
            raise RuntimeError('Guest command failed: '+output)
        self.child.expect('# ')
        return output

    def status(self):
        output = self.command('nanhu_irq_security status')
        match = re.search(r'SECURITY_STATUS (\{[^\r\n]+\})', output)
        if not match:
            raise RuntimeError('No complete status record: '+output)
        return json.loads(match.group(1))

    def close(self):
        self.child.close(force=True)
        if self.sock:
            self.reader.close()
            self.sock.close()
        if self.qmp_stream:
            self.qmp_stream.close()
        if self.qmp_sock:
            self.qmp_sock.close()
        self.log.close()
        self.temp.cleanup()


def run_case(manifest, case, out):
    result = {'case': case, 'profile': manifest['profile'], 'result': 'FAIL',
              'raw_log': str(out/'serial.log'), 'images': manifest['images']}
    guest = Guest(manifest, out)
    hard = manifest['profile'] == 'security-hardened'
    try:
        guest.boot()
        before = guest.status()
        result['before'] = before
        if case <= 7:
            result['expected'] = 'blocked' if hard or case <= 2 else 'succeed'
            output = guest.command(f'nanhu_irq_attack {case}')
            match = re.search(r'PROBE_RESULT (\{[^\r\n]+\})', output)
            if not match:
                raise RuntimeError('No probe result: '+output)
            probe = json.loads(match.group(1))
            result['probe'] = probe
            # EFAULT indicates a protected memory access. EPERM is the
            # Linux translation of SBI_EDENIED. Other errors are not passes.
            blocked = probe['error'] == (-1 if case == 7 else -14)
            result['actual'] = 'blocked' if blocked else 'succeed' if probe['error'] == 0 else 'error'
            after = guest.status()
            result['after'] = after
            unchanged = all(before[k] == after[k] for k in before)
            result['state_unchanged'] = int(unchanged)
            success = result['actual'] == result['expected']
            if result['expected'] == 'blocked':
                success &= unchanged
            elif case == 3:
                success &= after['events'] == before['events'] + 1
            elif case in (4, 5, 6):
                success &= probe['before'] != probe['after']
            # A7 must be assessed by path logs even if a malformed completion
            # disrupts the baseline guest; no crash is silently marked PASS.
            result['result'] = 'PASS' if success else 'FAIL'
        elif case == 8:
            sequence_plan = (
                (1, 'accept'),
                (1, 'reject-replay'),
                (3, 'reject-gap'),
                (65536, 'reject-range'),
                (0, 'reject-zero'),
                (2, 'accept'),
            )
            trace = []
            current = before
            for sequence, expected_action in sequence_plan:
                total_before = current['events'] + current['unexpected_events']
                guest.inject(45, sequence)
                # A pulse arriving while the PLIC source is still in service
                # may be coalesced.  Observe completion of each request before
                # issuing the next one so delivery and sequence validation are
                # two independently checkable facts.
                deadline = time.monotonic() + 3
                while True:
                    current = guest.status()
                    total_after = current['events'] + current['unexpected_events']
                    if total_after == total_before + 1:
                        break
                    if total_after > total_before + 1:
                        raise RuntimeError('More than one event observed for one injection')
                    if time.monotonic() > deadline:
                        raise RuntimeError(f'Sequence {sequence} was not acknowledged')
                    time.sleep(.01)
                actual_action = ('accept' if current['events'] >
                                 (trace[-1]['events'] if trace else before['events'])
                                 else 'reject')
                trace.append({'sequence': sequence,
                              'expected_action': expected_action,
                              'actual_action': actual_action,
                              'events': current['events'],
                              'unexpected_events': current['unexpected_events'],
                              'last_sequence': current['last_sequence']})
            after = current
            result['after'] = after
            result['sequence_trace'] = trace
            actions_ok = [x['actual_action'] for x in trace] == [
                'accept', 'reject', 'reject', 'reject', 'reject', 'accept']
            result['result'] = 'PASS' if (actions_ok and after['events'] == 2 and
                after['unexpected_events'] == 4 and after['memory_errors'] == 0 and
                after['last_sequence'] == 2 and
                after['digest'] == before['digest']) else 'FAIL'
        elif case == 9:
            trials = []
            for rate in (10, 50, 100):
                initial = guest.status()
                guest.child.sendline('nanhu_irq_security workload; echo __SEC_RC__$?')
                guest.child.expect('SECURITY_WORKLOAD_READY')
                # Let the call enter TEE; ns_interrupts is counted only while
                # the trusted workload is active, so overlap is checked.
                time.sleep(.1)
                begin = time.monotonic()
                for index in range(rate):
                    due = begin + index / rate
                    time.sleep(max(0, due - time.monotonic()))
                    guest.inject(44)
                guest.child.expect(r'__SEC_RC__(\d+)', timeout=30)
                rc = int(guest.child.match.group(1))
                guest.child.expect('# ')
                after = guest.status()
                handled = after['ns_interrupts'] - initial['ns_interrupts']
                trials.append({'requested_rate_hz': rate, 'duration_s': 1,
                    'injected': rate, 'tee_handled': handled,
                    'not_observed_in_tee': rate - handled,
                    'elapsed_guest_ticks': after['workload_end_tick'] - after['workload_start_tick'],
                    'memory_errors': after['memory_errors'],
                    'workload_errors': after['workload_errors'], 'exit_code': rc})
            result['trials'] = trials
            result['after'] = after
            result['result'] = 'PASS' if all(t['tee_handled'] > 0 and
                not t['memory_errors'] and not t['workload_errors'] and
                t['exit_code'] == 0 for t in trials) else 'FAIL'
            result['coverage_limit'] = 'Computational/stack integrity only; full GPR/FPU context and IRQ latency not yet measured'
        elif case == 10:
            sent = 16
            latencies = []
            for sequence in range(1, sent + 1):
                guest.inject(44)
                before_tick = int(guest.qtest('readq 0x3800bff8').split()[1], 16)
                guest.inject(45, sequence)
                # Stop-and-observe prevents silently treating PLIC level/edge
                # coalescing as a software loss or an exactly-once guarantee.
                deadline = time.monotonic() + 3
                while True:
                    after = guest.status()
                    if after['events'] == sequence:
                        break
                    if time.monotonic() > deadline:
                        raise RuntimeError('Secure event not acknowledged')
                    time.sleep(.01)
                delta = after['last_handler_tick'] - before_tick
                if delta < 0:
                    raise RuntimeError('Clock domains do not agree')
                latencies.append(delta / 10)  # 10 MHz ticks -> microseconds
            result['after'] = after
            result['injected'] = sent
            guest.log.flush()
            serial = (out/'serial.log').read_text()
            counts = {'m_claim': len(re.findall(r'\[SBI-PLIC\] CLAIM irq=45\b', serial)),
                      'tee_handle': len(re.findall(r'\[TEE-HANDLER\] ENTER irq=45\b', serial)),
                      'm_complete': len(re.findall(r'\[SBI-PLIC\] COMPLETE irq=45\b', serial))}
            result['linux_claim'] = len(re.findall(r'\[ree-plic\] claim cpu=\d+ hwirq=45\b', serial))
            ordered = sorted(latencies)
            result['latency_upper_bound_us'] = {'samples': latencies,
                'p50': ordered[(sent * 50 + 99)//100 - 1],
                'p95': ordered[(sent * 95 + 99)//100 - 1],
                'p99': ordered[(sent * 99 + 99)//100 - 1],
                'definition': 'qtest mtime read before injection to TEE handler entry; includes host/qtest scheduling'}
            result['counts'] = counts
            result['result'] = 'PASS' if (not result['linux_claim'] and all(v == sent for v in counts.values()) and
                after['events'] == sent and not after['unexpected_events'] and
                not after['memory_errors'] and after['digest'] == before['digest']) else 'FAIL'
        elif case == 11:
            # Independent PLIC in-service state-machine test.  Pause the CPU so
            # OpenSBI cannot consume the injected interrupt before qtest reads
            # the M-context claim register.
            claim_addr = 0x3c200004
            track_addr = 0x3c012000
            sec_src_addr = 0x3c010004
            irq = 45
            irq_bit = 1 << (irq - 32)
            trace = []
            paused = False
            try:
                guest.set_running(False)
                paused = True
                initial_track = guest.readl(track_addr)
                sec_src_before = guest.readl(sec_src_addr)
                guest.inject(irq, 1)
                first_claim = guest.readl(claim_addr)
                claimed_track = guest.readl(track_addr)
                second_claim_while_busy = guest.readl(claim_addr)
                after_second_claim = guest.readl(track_addr)

                guest.writel(claim_addr, irq - 1)
                after_wrong_irq = guest.readl(track_addr)

                guest.writel(sec_src_addr, sec_src_before & ~irq_bit)
                guest.writel(claim_addr, irq)
                after_security_mismatch = guest.readl(track_addr)
                guest.writel(sec_src_addr, sec_src_before)

                guest.writel(claim_addr, irq)
                after_valid_complete = guest.readl(track_addr)
                guest.writel(claim_addr, irq)
                after_spurious_complete = guest.readl(track_addr)

                guest.inject(irq, 2)
                reclaim = guest.readl(claim_addr)
                after_reclaim = guest.readl(track_addr)
                guest.writel(claim_addr, irq)
                final_track = guest.readl(track_addr)
                sec_src_after = guest.readl(sec_src_addr)
                trace = [
                    {'step': 'initial', 'track': initial_track},
                    {'step': 'claim', 'claim': first_claim, 'track': claimed_track},
                    {'step': 'claim_while_busy', 'claim': second_claim_while_busy,
                     'track': after_second_claim},
                    {'step': 'wrong_irq_complete', 'complete': irq - 1,
                     'track': after_wrong_irq},
                    {'step': 'security_mismatch_complete', 'complete': irq,
                     'track': after_security_mismatch},
                    {'step': 'valid_complete', 'complete': irq,
                     'track': after_valid_complete},
                    {'step': 'spurious_complete', 'complete': irq,
                     'track': after_spurious_complete},
                    {'step': 'reclaim', 'claim': reclaim, 'track': after_reclaim},
                    {'step': 'final_complete', 'complete': irq, 'track': final_track},
                ]
            finally:
                if paused:
                    guest.set_running(True)
            after = guest.status()
            result['after'] = after
            result['in_service_trace'] = trace
            result['registers'] = {
                'claim_complete': hex(claim_addr), 'track': hex(track_addr),
                'secure_source': hex(sec_src_addr), 'irq': irq,
                'track_encoding': 'irq_id<<2 | req_sec<<1 | in_service'
            }
            result['state_unchanged'] = int(all(before[k] == after[k] for k in before))
            result['checks'] = {
                'initial_idle': not (initial_track & 1),
                'secure_source_set': bool(sec_src_before & irq_bit),
                'first_claim_matches': first_claim == irq,
                'claim_sets_in_service': bool(claimed_track & 1),
                'claim_records_irq': (claimed_track >> 2) == irq,
                'claim_records_security': bool(claimed_track & 2),
                'second_claim_blocked': second_claim_while_busy == 0,
                'second_claim_preserves_state': after_second_claim == claimed_track,
                'wrong_irq_preserves_state': after_wrong_irq == claimed_track,
                'security_mismatch_preserves_state': after_security_mismatch == claimed_track,
                'valid_complete_clears_in_service': not (after_valid_complete & 1),
                'spurious_complete_no_effect': after_spurious_complete == after_valid_complete,
                'reclaim_after_complete': reclaim == irq and bool(after_reclaim & 1),
                'final_complete_clears_in_service': not (final_track & 1),
                'secure_source_restored': sec_src_after == sec_src_before,
                'trusted_state_unchanged': bool(result['state_unchanged']),
            }
            result['result'] = 'PASS' if all(result['checks'].values()) else 'FAIL'
        else:
            result['result'] = 'NOT_RUN'
            result['reason'] = 'Flood/context/latency acceptance not yet implemented'
    except pexpect.TIMEOUT as exc:
        result['actual'] = 'timeout'
        result['error'] = str(exc)
    except Exception as exc:
        result['actual'] = 'error'
        result['error'] = str(exc)
    finally:
        guest.close()
    (out/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(f"ATTACK_RESULT case=A{case} expected={result.get('expected', 'integrity')} "
          f"actual={result.get('actual', result['result'])} "
          f"state_unchanged={result.get('state_unchanged', 'unknown')} result={result['result']}", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=['security-baseline', 'security-hardened'], required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--cases', default='1,2,3,4,5,6,7,8,9,10,11')
    args = parser.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        parser.error('Output must be empty; preserve previous evidence')
    manifest = json.loads((ROOT/'build/irq-security'/args.profile/'manifest.json').read_text())
    if manifest['profile'] != args.profile:
        parser.error('Profile mismatch')
    for artifact in manifest['images'].values():
        if hashlib.sha256((ROOT/artifact['path']).read_bytes()).hexdigest() != artifact['sha256']:
            parser.error('Image checksum mismatch: '+artifact['path'])
    args.out.mkdir(parents=True, exist_ok=True)
    results = []
    for case in map(int, args.cases.split(',')):
        directory = args.out/f'A{case}'
        directory.mkdir()
        results.append(run_case(manifest, case, directory))
        (args.out/'attack_results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2)+'\n')
    return int(any(r['result'] != 'PASS' for r in results))


if __name__ == '__main__':
    raise SystemExit(main())
