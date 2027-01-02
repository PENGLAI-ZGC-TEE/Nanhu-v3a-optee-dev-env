#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD/build/e7color:$PWD/scripts" PYTHONDONTWRITEBYTECODE=1
d=${1:-build/iso-$(date +%Y%m%d-%H%M%S)}
mkdir "$d"
echo "Output directory $d"
p=scripts/e7_isolation
python3 "$p/select_cores.py" "$d"
bash "$p/business.sh" "$d"
bash "$p/paths.sh" "$d"
python3 "$p/compare.py" "$d"
cat "$d/report.md"
