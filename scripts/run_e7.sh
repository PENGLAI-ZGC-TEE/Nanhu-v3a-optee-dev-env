#!/usr/bin/env bash
# Run from the Nanhu workspace with its existing baseline images.
set -euo pipefail
cd "$(dirname "$0")/.."
source ../nanhu/env.sh
export PYTHONPATH=scripts PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/nh-e7-mpl
name=${1:-e7-$(date +%Y%m%d-%H%M%S)}
[[ $name =~ ^[a-zA-Z0-9_-]+$ ]] || exit 2
d=build/$name
mkdir "$d"
cp scripts/e7/{*.py,*.sh,REPLAY.md} "$d/"
git -C opensbi diff -- lib/sbi/sbi_domain_context.c >"$d/direct.patch"
python3 -m unittest test_pmp_batch_equivalence >"$d/packing.log" 2>&1
bash "$d/build.sh" >"$d/fw.log" 2>&1
python3 "$d/setup.py"
python3 "$d/probe.py" >"$d/probe.log" 2>&1
python3 "$d/regression.py" >"$d/regression.log" 2>&1
bash "$d/run.sh"
bash "$d/finish.sh"
