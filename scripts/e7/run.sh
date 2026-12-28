set -eu
d=$(dirname "$0")
main_runs() {
 for name in quiet1 quiet2; do
  python3 "$d/trials.py" "$name" >"$d/$name.log" 2>&1 || return 1
 done
 python3 "$d/repair.py" quiet1 quiet2 >"$d/repair.log" 2>&1
}
mixed_runs() {
 for name in mix mix2; do
  python3 "$d/mixed.py" "$name" >"$d/$name.log" 2>&1 || {
   test -s "$d/$name/report/audit.csv" || return 1
   python3 "$d/repair.py" "$name" >>"$d/$name.log" 2>&1 || return 1
  }
 done
}
pids=()
mixed_runs & pids+=($!)
python3 "$d/aux.py" >"$d/aux.log" 2>&1 & pids+=($!)
python3 "$d/trials.py" sizes >"$d/sizes.log" 2>&1 & pids+=($!)
( python3 "$d/path.py" >"$d/path.log" 2>&1 && python3 "$d/ordinary.py" >"$d/ordinary.log" 2>&1 ) & pids+=($!)
rc=0
for pid in "${pids[@]}";do wait "$pid" || rc=1;done
if [ "$rc" -eq 0 ]; then main_runs || rc=1; fi
exit "$rc"
