#!/usr/bin/env bash
# Every case x config x rep, N at a time; finished runs (status ok or timeout) are skipped, so rerun to resume.
#   matrix.sh [-j N] [-c "case1 case2"]
# Env: BENCH_CONFIGS="model effort;model effort" (default: the four configs), BENCH_REPS (default 2).
# Stops launching new runs once one hits a usage limit.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JOBS=3; CASES=""
while getopts "j:c:" o; do case $o in j) JOBS=$OPTARG;; c) CASES=$OPTARG;; *) exit 2;; esac; done
CONFIGS="${BENCH_CONFIGS:-claude-sonnet-5-5 medium;claude-sonnet-5-5 high;claude-opus-5-5 medium;claude-opus-5-5 high}"
REPS="${BENCH_REPS:-2}"
[ -n "$CASES" ] || CASES=$(python3 -I -c 'import json,sys;print(" ".join(c["id"] for c in json.load(open(sys.argv[1]))))' "$HERE/cases.json") \
  || { echo "cases.json missing or malformed: run cases.py first" >&2; exit 2; }
[ -n "${CASES// }" ] || { echo "no cases to run" >&2; exit 2; }
STOP="$HERE/runs/.limit"; FAILED="$HERE/runs/.failed"; rm -f "$STOP" "$FAILED"; mkdir -p "$HERE/runs"

one() {  # case model effort rep
  [ -e "$STOP" ] && return
  local d="$HERE/runs/$1/$2-$3-r$4"
  if [ -f "$d/status" ] && grep -qE '^(ok|timeout)$' "$d/status"; then return; fi
  "$HERE/run.sh" "$1" "$2" "$3" "$4"
  case $? in 0) ;; 75) touch "$STOP";; *) touch "$FAILED";; esac
}

# Interleave so a stop leaves every config with some data: rep outermost, then case.
for rep in $(seq 1 "$REPS"); do
  for c in $CASES; do
    IFS=';' read -ra CF <<<"$CONFIGS"
    for spec in "${CF[@]}"; do
      read -r model effort <<<"$spec"
      while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do sleep 2; done
      one "$c" "$model" "$effort" "$rep" &
    done
  done
done
wait
[ -e "$STOP" ] && { echo "usage limit hit; rerun to resume" >&2; exit 75; }
[ -e "$FAILED" ] && { echo "some runs failed (status fail); rerun to retry them" >&2; exit 1; }
echo "matrix done"
