#!/usr/bin/env bash
# Run after sourcing ../nanhu/env.sh from the repository root.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
root=${1:?Usage: bash scripts/run_e73d.sh OUTPUT [--replay]}
case ${2:-} in
  '') mkdir -p "$root"
      if [[ -e "$root/run01" || -e "$root/control01" ]]; then
          echo "Use a fresh directory or --replay" >&2
          exit 1
      fi
      python3 -m irqbench.standard "$root/run01"
      python3 -m irqbench.standard_control "$root/control01" ;;
  --replay) python3 -m irqbench.standard_control "$root/control01" --replay ;;
  *) echo "Expected --replay" >&2; exit 2 ;;
esac
python3 -m irqbench.standard_report "$root/run01"
python3 -m irqbench.standard_plot "$root/run01"
python3 -m irqbench.standard_tables "$root"
