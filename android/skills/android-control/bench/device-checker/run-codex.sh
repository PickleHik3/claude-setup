#!/usr/bin/env bash
# One timed device-checker run by headless Codex: run-codex.sh MODEL EFFORT [SLOT] [CAP_MIN]
# Writes <out>/<run>/ with brief.md, codex.jsonl (every event), stderr.log, final.json, answers.json,
# shots/, ad.jsonl (this run's ad commands) and meta.json (wall time, exit). Score with score.py.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL="${1:?model}"; EFFORT="${2:?effort}"; SLOT="${3:-local-2}"; CAP="${4:-45}"
APK="${BENCH_APK:-$HOME/.cache/ad-bench-terl-332053dd6-x86_64.apk}"
OUT="${BENCH_OUT:-$HOME/reports/device-checker-bench}"
RUN="codex-${MODEL}-${EFFORT}-$(date +%m%d-%H%M%S)"
DIR="$OUT/$RUN"; mkdir -p "$DIR/shots"
sed -e "s|{SLOT}|$SLOT|g" -e "s|{RUNDIR}|$DIR|g" -e "s|{APK}|$APK|g" "$HERE/brief.md" > "$DIR/brief.md"
export AD_RUN="$RUN" AD_OWNER="bench-$RUN" AD_LOG="$DIR/ad.jsonl"
A="$HERE/../../ad"
t0=$(date +%s)
timeout --signal=TERM --kill-after=30 "${CAP}m" \
  codex exec --skip-git-repo-check -s danger-full-access -C "$DIR" \
    -m "$MODEL" -c "model_reasoning_effort=\"$EFFORT\"" -c shell_environment_policy.inherit=all \
    --json --color never -o "$DIR/final.json" - < "$DIR/brief.md" > "$DIR/codex.jsonl" 2> "$DIR/stderr.log"
rc=$?
t1=$(date +%s)
# Whatever the run left behind: free the slot so the next run starts from a stopped emulator.
"$A" -s "$SLOT" lease release >/dev/null 2>&1 || true
printf '{"run":"%s","runner":"codex","model":"%s","effort":"%s","slot":"%s","wall_s":%s,"exit":%s,"cap_min":%s}\n' \
  "$RUN" "$MODEL" "$EFFORT" "$SLOT" "$((t1 - t0))" "$rc" "$CAP" > "$DIR/meta.json"
echo "$DIR"
