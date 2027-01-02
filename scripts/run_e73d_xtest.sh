#!/usr/bin/env bash
# Source ../nanhu/env.sh once before running this entry point.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
out=${1:?Usage: bash scripts/run_e73d_xtest.sh OUTPUT [--replay]}
case ${2:-} in
    '') python3 -m irqbench.xtest_native "$out" ;;
    --replay) ;;
    *) echo 'Expected --replay' >&2; exit 2 ;;
esac
python3 -m irqbench.xtest_native_report "$out"
python3 -m irqbench.xtest_native_publish "$out"
