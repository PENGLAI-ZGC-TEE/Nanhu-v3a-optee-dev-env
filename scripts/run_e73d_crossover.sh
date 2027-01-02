#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
out=${1:?Usage: bash scripts/run_e73d_crossover.sh OUTPUT [--replay]}
case ${2:-} in
    '') python3 -m irqbench.crossover "$out" ;;
    --replay) ;;
    *) echo "Expected --replay" >&2; exit 2 ;;
esac
python3 -m irqbench.crossover_report "$out"
opt=()
if [[ -f build/e73d/run01/blocks.csv ]]; then
    opt=(--old build/e73d/run01)
fi
python3 -m irqbench.crossover_publish "$out" "${opt[@]}"
