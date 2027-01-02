set -eu
export PYTHONPATH="$PWD/build/e7color:$PWD/scripts" PYTHONDONTWRITEBYTECODE=1
d=$1/e72
mkdir "$d"
python3 scripts/e7_isolation/select_cores.py "$d"
python3 scripts/e7_isolation/paths.py "$d" monitor >"$d/monitor.log" 2>&1 &
mon=$!
trap 'kill "$mon" 2>/dev/null || true' EXIT
python3 -u scripts/e7_isolation/paths.py "$d" collect >"$d/path.log" 2>&1
wait "$mon"
trap - EXIT
tail -2 "$d/path.log"
