#!/usr/bin/env bash
# Replay both waves and rebuild all tables without booting guests.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
root=${1:-build/e73d2}
python3 -m irqbench.crossover_report "$root/run01"
python3 -m irqbench.crossover_repeat "$root/run02" --replay
opt=()
if [[ -f build/e73d/run01/blocks.csv ]]; then
    opt=(--old build/e73d/run01)
fi
python3 -m irqbench.crossover_merge "$root" "${opt[@]}"
