#!/usr/bin/env bash
# From the project root, first source ../nanhu/env.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
root=${1:?Usage: bash scripts/run_e73d_clock.sh ROOT [--replay]}
case ${2:-} in
    '') mkdir -p "$root"
        if [[ -e "$root/run01" || -e "$root/normal01" ]]; then
            echo 'Use a fresh directory or --replay' >&2
            exit 1
        fi
        python3 -m irqbench.fixed_clock "$root/run01"
        python3 -m irqbench.native_clock "$root/normal01" ;;
    --replay) python3 -m irqbench.native_clock "$root/normal01" --replay ;;
    *) echo 'Expected --replay' >&2; exit 2 ;;
esac
python3 -m irqbench.fixed_report "$root/run01"
python3 -m irqbench.fixed_publish "$root"
