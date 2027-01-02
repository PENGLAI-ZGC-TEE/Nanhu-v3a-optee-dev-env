set -eu
d=$1
p=scripts/e7_isolation/run.py
export PYTHONPATH="$PWD/build/e7color:$PWD/scripts" PYTHONDONTWRITEBYTECODE=1
test ! -e "$d/e73"
python3 -u "$p" "$d" collect >"$d/e73.log" 2>&1 &
pid=$!
while [ ! -d "$d/e73" ];do kill -0 "$pid";sleep .2;done
python3 "$p" "$d" sample >"$d/sample.log" 2>&1 &
mon=$!
trap 'kill "$mon" 2>/dev/null || true' EXIT
wait "$pid"
wait "$mon"
trap - EXIT
python3 -m newbench.unified_wait "$d/e73"
python3 -m newbench.wave_analysis "$d/e73"
