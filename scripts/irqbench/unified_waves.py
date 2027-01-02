"""Balanced six-worker rerun. Keep unified.py and its plan compatible with run02."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from . import standard as s, unified as u, unified_report as report

WAVES=((0,7,2,9,4,11),(6,1,8,3,10,5))


def design():
    return dict(waves=[list(w) for w in WAVES],driver=s.sha(Path(__file__)),
                pins=[list(x) for x in s.PINS],comparison='run02',workers=6)


def run(out,replay):
    original=s.PINS
    try:
        s.PINS=original[:6]*2
        if not replay:
            meta=u.plan()
            out.mkdir(parents=True)
            s.put(out/'plan.json',meta)
            s.put(out/'waves.json',design())
            for wave in WAVES:
                with ProcessPoolExecutor(6) as pool:
                    jobs=[pool.submit(u.pair,out,i,meta['models']) for i in wave]
                    for job in jobs:
                        job.result()
        s.require(report.read(out/'waves.json')==design(),'wave plan')
        def limits(i):
            return [report.read(out/f'{i:02}-{arm}'/'raw.json') for arm in u.order(i)]
        for wave in WAVES:
            rows=[limits(i) for i in wave]
            s.require(max(x['started'] for x,y in rows)<min(y['ended'] for x,y in rows),'wave concurrency')
        s.require(max(limits(i)[1]['ended'] for i in WAVES[0])<=min(limits(i)[0]['started'] for i in WAVES[1]),'waves overlap')
        report.report(out)
    finally:
        s.PINS=original


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--replay',action='store_true')
    args=parser.parse_args()
    run(args.out,args.replay)
