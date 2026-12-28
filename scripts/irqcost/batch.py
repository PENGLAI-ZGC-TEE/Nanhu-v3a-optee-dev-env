"""Paired E7.3 with the same Nanhu PMP batching in both firmware images."""
from pathlib import Path
import sys
from . import zero, analysis, report
from paper_v2.build import ROOT, put, sha
from paper_v2.collect import profile

def prepare(out):
    for group in ['baseline','hardened']:
        m=profile(zero.MODEL,group)
        fw=out/group/'platform/generic/firmware/fw_jump.bin'
        assert (ROOT/m['images']['dtb']['path']).read_bytes() in fw.read_bytes()
        m['images']['firmware']=dict(path=str(fw.relative_to(ROOT)),sha256=sha(fw))
        dest=out/'model'/group
        dest.mkdir(parents=True)
        put(dest/'manifest.json',m)
    put(out/'hashes.json',{str(p.relative_to(ROOT)):sha(p) for p in [
        ROOT/'opensbi/lib/sbi/sbi_domain_context.c',Path(__file__),out/'build.sh']})
    zero.MODEL=out/'model'
    zero.capture(out/'zero01')

def replay(out):
    analysis.BASE=out
    analysis.DEST=out/'report'
    analysis.DEST.mkdir(exist_ok=True)
    for f,d in analysis.read(out/'hashes.json').items():
        analysis.require(sha(ROOT/f)==d,f)
    rows=analysis.zero_rows()
    analysis.write('zero_trials',rows)
    for r in report.summarize_zero(rows):
        if r['metric']=='xtest':
            print(r)

if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    if sys.argv[2]=='run':
        prepare(out)
    replay(out)
