#!/usr/bin/env bash
# From the project root, first source ../nanhu/env.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
out=${1:?Usage: bash scripts/run_e73_unified.sh OUTPUT [--replay]}
case ${2:-} in
    '') if [[ ! -d build/e73unified/model ]]; then
            python3 -m irqbench.unified_model
        fi
        python3 -m irqbench.unified "$out" ;;
    --replay) ;;
    *) echo 'Expected --replay' >&2; exit 2 ;;
esac
python3 -m irqbench.unified_report "$out"
python3 -m irqbench.unified_publish "$out"
python3 -m irqbench.unified_sensitivity "$out"
python3 -m irqbench.unified_wait "$out"
