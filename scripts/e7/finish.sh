set -eu
d=$(dirname "$0")
python3 "$d/verify.py" >"$d/verify.log"
python3 "$d/analyze.py" >"$d/analysis.log"
python3 "$d/stability.py"
python3 "$d/report.py"
python3 "$d/plot.py"
python3 "$d/pack.py"
