"""Run selected community regressions on the existing hardened image."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paper_v2.collect import Lab, ROOT, profile


CASES = (1025, 1026, 1027, 1028, 1032)


def classify(case, log, rc):
    stats = re.search(r'^(\d+) subtests? of which (\d+) failed$', log, re.M)
    if rc or (stats and int(stats[2])):
        return 'FAIL'
    if not (stats and re.search(fr'^regression_{case} OK$', log, re.M)
            and '1 test case of which 0 failed' in log and 'TEE test application done!' in log):
        return 'UNVERIFIED'
    if not int(stats[1]):
        return 'SKIP'
    if re.search(r'skip test|skipping test|not checked|not available', log, re.I):
        return 'PARTIAL'
    return 'PASS'


def summarize(out):
    rows = json.loads((out/'results.json').read_text())
    boots = json.loads((out/'plan.json').read_text())['boots']
    expected = [(i+1, c) for i in range(boots) for c in CASES]
    if boots <= 0 or [(r['boot'], r['case']) for r in rows] != expected:
        raise ValueError('incomplete run')
    lines = ['# 南湖加固镜像 xtest 回归', '', '|启动|用例|结果|日志|','|---|---|---|---|']
    for r in rows:
        case = r['case']
        path = f"boot{r['boot']:02}/{case}.log"
        log = (out/path).read_text()
        r['status'] = classify(case, log, r['rc'])
        lines.append(f"|{r['boot']}|{case}|{r['status']}|[记录]({path})|")
    (out/'report.md').write_text('\n'.join(lines)+'\n')
    (out/'results.json').write_text(json.dumps(rows, indent=2))
    return int(any(r['status'] in ('FAIL','UNVERIFIED') for r in rows))


def run(out, boots):
    model = ROOT / 'build/paper-security-v2/model01'
    m = profile(model, 'hardened')
    out.mkdir(parents=True)
    (out/'plan.json').write_text(json.dumps(dict(boots=boots, cases=CASES)))
    (out/'manifest.json').write_text(json.dumps(m, indent=2))
    rows = []
    for i in range(boots):
        path = out/f'boot{i+1:02}'
        path.mkdir()
        lab = Lab(m, path)
        try:
            lab.boot()
            for case in CASES:
                lab.child.sendline(f'xtest -t regression {case}; echo __SEC_RC__$?')
                lab.child.expect(r'__SEC_RC__(\d+)', timeout=90)
                log = lab.child.before.replace('\r','')
                rc = int(lab.child.match[1])
                lab.child.expect('# ')
                (path/f'{case}.log').write_text(log)
                status = classify(case, log, rc)
                rows.append(dict(boot=i+1, case=case, rc=rc, status=status))
                (out/'results.json').write_text(json.dumps(rows, indent=2))
                print(rows[-1], flush=True)
        finally:
            lab.close()
    return summarize(out)


if __name__ == '__main__':
    dest = Path(sys.argv[1]).resolve()
    sys.exit(summarize(dest) if sys.argv[2] == 'report' else run(dest, int(sys.argv[2])))
