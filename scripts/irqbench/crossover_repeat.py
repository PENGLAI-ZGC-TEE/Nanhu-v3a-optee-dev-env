"""Independent fixed-size repeat of all cells, with new order seeds and one spare CPU trio."""
from . import crossover as c
from pathlib import Path
import argparse

PINS=[(25,26,27) if i==2 else p for i,p in enumerate(c.PINS)]
original_arms=c.arms


def repeat_arms(i,case,dose):
    return original_arms(i+12,case,dose)


def configure():
    c.PINS=PINS
    c.arms=repeat_arms


def launch(out):
    out.mkdir(parents=True)
    c.put(out/'plan.json',dict(estimator=c.ESTIMATOR,cases=c.CASES,targets=c.TARGETS,pins=PINS,
          model=c.profile(c.MODEL,'hardened'),schedule=[list(c.schedule(i)) for i in range(12)],
          driver=c.sha(Path(c.__file__)),repeat_driver=c.sha(Path(__file__)),workers=12,
          design='Fixed 12 additional boots, all doses, no sign-based stopping. Report both rounds and pooled results.'))
    with c.ProcessPoolExecutor(12,initializer=configure) as pool:
        list(pool.map(c.run,[(out,i) for i in range(12)]))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--replay',action='store_true')
    args=parser.parse_args()
    configure()
    if not args.replay:
        launch(args.out)
    from .crossover_report import read,report,require
    require(read(args.out/'plan.json')['repeat_driver']==c.sha(Path(__file__)),'repeat version')
    report(args.out)
