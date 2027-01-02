#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
python3 -m irqbench.unified_waves "$@"
for step in unified_publish unified_sensitivity unified_wait; do
    python3 -m irqbench."$step" "$1"
done
if [[ -s "$1/host.csv" ]]; then
    python3 -m irqbench.wave_analysis "$1"
fi
if [[ -f "$1/../prior_review/trials.csv" && -f "$1/../run02/trials.csv" && -f build/e73d5/run01/trials.csv ]]; then
    python3 -m irqbench.wave_compare "$1"
fi
