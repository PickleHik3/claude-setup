#!/usr/bin/env bash
# A device round by headless Codex, logged: run-codex-brief.sh BRIEF.md OUT_DIR [MODEL] [EFFORT] [CAP_MIN]
# Leaves in OUT_DIR: codex.jsonl (every event; tail it for progress), stderr.log, final.md (the
# last message), ad.jsonl (every ad command with its duration and exit code), meta.json (wall
# time, exit code; exit 124 means the time cap ended it). Detach it for runs over ten minutes:
#   setsid nohup run-codex-brief.sh brief.md out > out/run.log 2>&1 < /dev/null &
set -uo pipefail
BRIEF="${1:?brief file}"; DIR="${2:?output directory}"
MODEL="${3:-gpt-6.2-sol}"; EFFORT="${4:-medium}"; CAP="${5:-45}"
mkdir -p "$DIR"
RUN="$(basename "$DIR")-$(date +%m%d-%H%M%S)"
export AD_RUN="$RUN" AD_LOG="$DIR/ad.jsonl"
t0=$(date +%s)
timeout --signal=TERM --kill-after=30 "${CAP}m" \
  codex exec --skip-git-repo-check -s danger-full-access -C "$DIR" \
    -m "$MODEL" -c "model_reasoning_effort=\"$EFFORT\"" -c shell_environment_policy.inherit=all \
    --json --color never -o "$DIR/final.md" - < "$BRIEF" > "$DIR/codex.jsonl" 2> "$DIR/stderr.log"
rc=$?
printf '{"run":"%s","model":"%s","effort":"%s","wall_s":%s,"exit":%s,"cap_min":%s}\n' \
  "$RUN" "$MODEL" "$EFFORT" "$(( $(date +%s) - t0 ))" "$rc" "$CAP" > "$DIR/meta.json"
