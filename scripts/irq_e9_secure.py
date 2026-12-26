#!/usr/bin/env python3
"""Build or collect the E9 direct trusted workload in an isolated tree."""
import argparse
from pathlib import Path
from e9.secure import build_secure, collect_secure, DEFAULT, ROOT

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('build','run'))
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--base',type=Path,default=DEFAULT)
    parser.add_argument('--model',type=Path,default=ROOT/'build/e9/secure01')
    parser.add_argument('--cpus',type=int,nargs=3,default=[24,23,25])
    args=parser.parse_args()
    if args.action=='build':
        build_secure(args.out.resolve(),args.base.resolve())
    else:
        collect_secure(args.out.resolve(),args.model.resolve(),args.cpus)
