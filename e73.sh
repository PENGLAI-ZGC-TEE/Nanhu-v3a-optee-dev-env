#!/usr/bin/env bash
# Run from anywhere in the Nanhu workspace.
set -eo pipefail
cd "$(dirname "$(readlink -f "$0")")"
source ../nanhu/env.sh
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="${MPLCONFIGDIR:-$PWD/build/e73unified/.mpl}"
exec python3 -u -m irqbench.e73 "$@"
