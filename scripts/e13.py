"""E1.3: single-hart simultaneous pending IRQ44/45, using the E7 S observer."""
import argparse
import csv
import json
import random
import re
import time
from pathlib import Path

from paper_v2.build import ROOT, put, qemu, sha
from paper_v2.collect import Lab, profile
from paper_v2.checks import require

MODEL = ROOT / 'build/e7final/route'
BASE = 0x3c000000
REG = dict(p44=0xb0, p45=0xb4, pending=0x1004, en_m=0x2004, en_s=0x2084,
           sec=0x10004, ws=0x11000, track_m=0x12000, track_s=0x12004,
           th_m=0x200000, th_s=0x201000)
PRIORITIES = [(1, 1), (7, 1), (1, 7)]
ORDERS = [(44, 45), (45, 44)]
MASK = 0x3000


def hmp(g, cmd):
    return g.qmp('human-monitor-command', {'command-line': cmd})


def registers(g):
    return {k: int(v, 16) for k, v in re.findall(
        r'^\s*(pc|mstatus|mip|mie|mideleg)\s+([0-9a-f]+)', hmp(g, 'info registers'), re.M)}


def state(g):
    return {k: g.readl(BASE + off) for k, off in REG.items()}


def ready(cpu, p, world):
    # REE busy user loop, TEE code with SIE. Exclude SBI.
    pc = cpu['pc']
    loc = (0x81000000 <= pc < 0x82000000 and cpu['mstatus'] & 2 if world else
           0x100000000 <= pc < 1 << 38)
    return bool(loc and p['ws'] == world and not cpu['mip'] & 0xa00
                and not p['pending'] & MASK and not (p['track_m'] | p['track_s']) & 1
                and cpu['mie'] & 0xa00 == 0xa00 and cpu['mideleg'] & 0xa00 == 0x200)


def trial(g, row):
    world = row['world']
    for attempt in range(100):
        g.set_running(False)
        cpu, p = registers(g), state(g)
        if ready(cpu, p, world):
            break
        g.set_running(True)
        time.sleep(.001)
    else:
        raise RuntimeError(('no eligible execution window', cpu, p))
    row.update(before=p, cpu_before=cpu, retries=attempt)
    for irq, priority in zip((44, 45), row['priority']):
        g.writel(BASE + 4*irq, priority)
    path = g.out / 'qemu.log'
    require(not hmp(g, 'log guest_errors,int'), 'enable trace')
    row['start'] = path.stat().st_size
    for irq in row['inject']:
        g.inject(irq, row['seq'] if irq == 45 else 1)
    row.update(armed=state(g), cpu=registers(g))
    require(g.qmp('query-status')['status'] == 'paused', 'not paused')
    g.set_running(True)
    with path.open('rb') as log:
        log.seek(row['start'])
        deadline = time.monotonic() + 1
        seen = set()
        while seen != {44, 45}:
            line = log.readline()
            if line.startswith((b'PV2 44 ', b'PV2 45 ')):
                seen.add(int(line.split()[1]))
            if not line:
                time.sleep(.0005)
            if time.monotonic() > deadline:
                raise TimeoutError(('trap return', seen))
    g.set_running(False)
    row['end'] = path.stat().st_size
    require(not hmp(g, 'log guest_errors'), 'disable trace')
    for irq in (44, 45):
        g.writel(BASE + 4*irq, p[f'p{irq}'])
    row.update(after=state(g), snap=g.snap())
    g.set_running(True)
    if not world:
        g.child.expect(r'\[ree-plic\] eoi cpu=0 hwirq=44', timeout=4)


def collect(out, boot, model, policy):
    out.mkdir()
    manifest = profile(model, 'hardened')
    g = Lab(manifest, out)
    r = dict(boot=boot, manifest=manifest, policy=policy, rows=[])
    try:
        g.boot()
        r['initial'] = g.status()
        g.command('(while :; do :; done) & busy=$!')
        for world in (0, 1):
            if world:
                g.command('kill "$busy"')
                g.begin()
            schedule = [(pr, order) for pr in PRIORITIES for order in ORDERS]
            random.Random(1300 + 2*boot + world).shuffle(schedule)
            for pr, order in schedule:
                row = dict(world=world, priority=pr, inject=order, seq=len(r['rows'])+1)
                r['rows'].append(row)
                trial(g, row)
            if world:
                r['workload'] = g.end()
        r['final'] = g.status()
    finally:
        g.close()
        put(out/'raw.json', r)


def verify_row(row, log, policy):
    w, seq = row['world'], row['seq']
    a, b, z = (row[k] for k in ('armed', 'before', 'after'))
    cpu = row['cpu']
    require(ready(row['cpu_before'], b, w), 'execution window')
    require(all(cpu[k] == row['cpu_before'][k] for k in ('pc','mstatus','mie','mideleg')),
            'CPU moved')
    require(a['pending'] & MASK == MASK and cpu['mip'] & 0xa00 == (0x200 if w else 0xa00),
            'co-pending sources and external lines')
    require(a['ws'] == w and a['sec'] & MASK == 0x2000 and a['en_m'] & MASK == 0x2000
            and a['en_s'] & MASK == (MASK if w else 0x1000) and a['th_m'] == a['th_s'] == 0,
            'routing preconditions')
    require([a['p44'], a['p45']] == row['priority'] and
            b['p44'] == b['p45'] == z['p44'] == z['p45'] == 1, 'priority readback')
    require(not z['pending'] & MASK and not (z['track_m'] | z['track_s']) & 1,
            'final idle')
    require(row['snap'][3:6] == [seq, seq, max(0, seq-6)], 'trusted counters')
    order = [45, 44] if policy == 'secure-first' or not w or a['p45'] > a['p44'] else [44, 45]
    trace = log[row['start']:row['end']].decode()
    traps = re.findall(r'async:1, .*?desc=([ms])_external', trace)
    actions = re.findall(r'plic-tee (claim|complete): ctx=(\d) hart=0 mode=(.) irq=(\d+) sec=(\d) ws=(\d)', trace)
    returns = [list(map(int, line.split())) for line in re.findall(r'^PV2 (.*)$', trace, re.M)]
    modes = 'SS' if w else 'MS'
    require(''.join(traps).upper() == modes, ('external traps', traps))
    expected = []
    for irq, mode in zip(order, modes):
        for action in ['claim', 'complete']:
            expected.append((action, str(int(mode == 'S')), mode, str(irq), str(irq-44), str(w)))
    require(actions == expected, ('claim/complete', actions))
    require(len(returns) == 2, 'returns')
    for irq, mode, ret in zip(order, modes, returns):
        require(ret[:4] == [irq, int(mode=='S'), w, irq-44] and ret[9:] == [0,1,1,1,1]
                and ret[4:9] == sorted(ret[4:9]), ('return context', ret))
    require(returns[0][8] <= returns[1][5], 'return order')
    return dict(seq=seq, world=['REE','TEE'][w], p44=a['p44'], p45=a['p45'],
                inject_first=row['inject'][0], pending=hex(a['pending']), mip=hex(cpu['mip']),
                traps=''.join(traps).upper(), first=int(actions[0][3]), second=int(actions[2][3]),
                completed=' '.join(x[3] for x in actions if x[0]=='complete'))


def replay(out, boots):
    results = []
    for i in range(boots):
        d = out/f'{i:02}'
        r = json.loads((d/'raw.json').read_text())
        if i == 0:
            manifest = r['manifest']
            policy = r.get('policy', 'legacy')
        require(policy in ('legacy', 'secure-first') and r.get('policy','legacy') == policy, 'policy')
        require(r['manifest'] == manifest and r['boot'] == i, 'manifest/boot')
        s = r['final']
        require(s['events'] == s['last_sequence'] == 12 and s['ns_interrupts'] == 6
                and not (s['unexpected_events'] or s['memory_errors'] or s['workload_errors'])
                and r['initial']['events'] == 0 and s['workloads'] == 1, 'final status')
        log = (d/'qemu.log').read_bytes()
        writes = []
        cases = []
        for n, row in enumerate(r['rows'], 1):
            require(row['seq'] == n and row['world'] == int(n>6), 'sequence')
            cases.append((row['world'], tuple(row['priority']), tuple(row['inject'])))
            writes.extend([(BASE+176,row['priority'][0]), (BASE+180,row['priority'][1])])
            writes.extend((0x30002000,3) if irq==44 else (0x30003000,2*n+1) for irq in row['inject'])
            writes.extend([(BASE+176,1), (BASE+180,1)])
            try:
                results.append(dict(boot=i, **verify_row(row, log, policy)))
            except ValueError as e:
                raise ValueError((i,n,e)) from e
        require(sorted(cases) == sorted((w,p,o) for w in (0,1) for p in PRIORITIES for o in ORDERS),
                'case coverage')
        q = (d/'qtest.log').read_text()
        require(re.findall(r'writel (\S+) (\S+)', q) == [(hex(a),hex(v)) for a,v in writes],
                'QTest injection and restoration')
        reads = [(int(a, 16), int(v, 16)) for a, v in re.findall(
            r'readl (0x\w+)\n\[S [^\n]+ OK (0x\w+)', q)]
        pos = 0
        for row in r['rows']:
            pos += len(REG)*row['retries']
            for phase in ('before', 'armed', 'after'):
                expected = [(BASE+off, row[phase][k]) for k, off in REG.items()]
                require(reads[pos:pos+len(REG)] == expected, ('QTest readback', phase))
                pos += len(REG)
        require(pos == len(reads), 'extra register reads')
        require((d/'serial.log').read_text().count('[ree-plic] eoi cpu=0 hwirq=44') == 6,
                'Linux IRQ44 completion')
    with (out/'results.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=results[0])
        writer.writeheader()
        writer.writerows(results)
    for w in ['REE','TEE']:
        for p in PRIORITIES:
            rows = [x for x in results if x['world']==w and (x['p44'],x['p45'])==p]
            print(w, p, 'IRQ45 first', sum(x['first']==45 for x in rows), '/',len(rows))
    print('PASS',len(results),'pairs')


def build_model(model):
    """Rebuild the observer from the checked-out PLIC, reuse verified E7 guest images."""
    from shutil import copyfile
    (model/'hardened').mkdir(parents=True)
    manifest = profile(MODEL, 'hardened')
    qemu(model)
    manifest['images']['qemu'] = dict(path=str((model/'qemu').relative_to(ROOT)),
                                   sha256=sha(model/'qemu'))
    put(model/'hardened/manifest.json', manifest)
    copyfile(ROOT/manifest['images']['dtb']['path'], model/'hardened/nanhu.dtb')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--boots', type=int, default=10)
    parser.add_argument('--model', type=Path, help='existing instrumented model directory')
    parser.add_argument('--policy', choices=('legacy','secure-first'), default='secure-first')
    parser.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    if args.boots < 1:
        parser.error('positive boot count required')
    out = args.out.resolve()
    if not args.replay:
        out.mkdir(parents=True)
        model = args.model
        if model is None:
            if args.policy == 'legacy':
                model = MODEL
            else:
                model = out/'model'
                build_model(model)
        for i in range(args.boots):
            collect(out/f'{i:02}', i, model.resolve(), args.policy)
    replay(out, args.boots)
