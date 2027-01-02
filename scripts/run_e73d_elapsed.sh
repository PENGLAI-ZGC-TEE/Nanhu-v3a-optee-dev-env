#!/usr/bin/env bash
# From the project root, first source ../nanhu/env.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
out=${1:?Usage: bash scripts/run_e73d_elapsed.sh OUTPUT [--replay]}
case ${2:-} in
    '') python3 -m irqbench.elapsed "$out" ;;
    --replay) ;;
    *) echo 'Expected --replay' >&2; exit 2 ;;
esac
python3 -m irqbench.elapsed_report "$out"
python3 -m irqbench.elapsed_publish "$out"
