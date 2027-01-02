"""Same v3 windows under the default QEMU virtual clock for sensitivity analysis."""
import argparse
from pathlib import Path
from . import fixed_clock as c

# Dedicated physical vCPU cores. Host I/O and driver threads use SMT siblings
# of the other run's driver and I/O threads. No sharing of guest vCPU cores.
PINS=[(driver+56,driver+1,io+56) for io,cpu,driver in c.PINS]


def configure():
    c.PINS=PINS
    c.CLOCK=[]
    c.Guest.extra_qemu_args=[]
    c.PLAN={**c.PLAN,'clock':[]}


def launch(out):
    out.mkdir(parents=True)
    c.put(out/'plan.json',dict(design=c.PLAN,estimator=c.ESTIMATOR,cases=c.CASES,
          targets=c.TARGETS,pins=PINS,model=c.profile(c.MODEL,'hardened'),
          schedule=[list(c.schedule(i)) for i in range(12)],driver=c.sha(Path(c.__file__)),
          sensitivity_driver=c.sha(Path(__file__)),workers=12))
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
    from .fixed_report import read,report,require
    require(read(args.out/'plan.json')['sensitivity_driver']==c.sha(Path(__file__)),'sensitivity version')
    report(args.out)
