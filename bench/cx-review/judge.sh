#!/usr/bin/env bash
# Blind adjudication of one case's pool: judge.sh CASE
# One read-only run, clone at head (BENCH_JUDGE_MODEL, default claude-opus-5-5; BENCH_JUDGE_EFFORT, default
# high). Retries once on malformed JSON. Writes runs/CASE/judgement.json (+ judge-meta.json with cost and
# time; judge-raw*.json). With BENCH_JUDGE_TAG=T every file is named judgement-T.json, judge-T-*.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CASE="${1:?case}"
CAP_MIN="${BENCH_JUDGE_CAP_MIN:-40}"
# BENCH_ACCOUNT lib (CLAUDE_CONFIG_DIR=~/.claude_lib, default) | own (the default profile), as run.sh.
SETENV=(); [ "${BENCH_ACCOUNT:-lib}" = lib ] && SETENV=(CLAUDE_CONFIG_DIR="$HOME/.claude_lib")
REPO="${BENCH_REPO:?set BENCH_REPO to the repo the cases come from}"
WORK="${BENCH_WORK:-$HOME/.cache/cx-review-bench}"
OUT="$HERE/runs/$CASE"
JMODEL="${BENCH_JUDGE_MODEL:-claude-opus-5-5}"; JEFFORT="${BENCH_JUDGE_EFFORT:-high}"
J="judge${BENCH_JUDGE_TAG:+-$BENCH_JUDGE_TAG}"
[ -f "$OUT/pool.json" ] || { echo "run pool.py $CASE first" >&2; exit 2; }
HEAD=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["head"])' "$OUT/pool.json")
CLONE="$WORK/$CASE-$J"
mkdir -p "$WORK"; rm -rf "$CLONE"
git clone -q --shared --no-checkout "$REPO" "$CLONE" && git -C "$CLONE" remote remove origin \
  && git -C "$CLONE" checkout -q --detach "$HEAD" || { echo "clone failed" >&2; exit 1; }
python3 -I "$HERE/judge_lib.py" prompt "$CASE" >"$OUT/$J-prompt.md"

UNSET=()
for v in $(env | sed -n 's/^\(CLAUDE[A-Za-z0-9_]*\|ANTHROPIC_[A-Za-z0-9_]*\)=.*/\1/p'); do
  UNSET+=(-u "$v")
done

STATUS=fail; TOTAL=0
for TRY in 1 2; do
  RAW="$OUT/$J-raw$TRY.json"; T0=$(date +%s)
  ( cd "$CLONE" && timeout --kill-after=20 "${CAP_MIN}m" \
    env "${UNSET[@]}" "${SETENV[@]}" \
    claude -p --model "$JMODEL" --effort "$JEFFORT" --output-format json --strict-mcp-config \
      --no-session-persistence \
      --restricted --permission-mode dontAsk \
      --tools "Read,Grep,Glob,Bash" --allowedTools "Read" "Grep" "Glob" "Bash(git log:*)" "Bash(git diff:*)" \
      "Bash(git show:*)" "Bash(git status:*)" "Bash(git blame:*)" "Bash(git grep:*)" "Bash(git ls-files:*)" \
      "Bash(git rev-parse:*)" "Bash(git merge-base:*)" "Bash(git cat-file:*)" "Bash(git branch --show-current)" \
    <"$OUT/$J-prompt.md" >"$RAW" 2>"$OUT/$J-stderr$TRY.log" )
  RC=$?; SECS=$(( $(date +%s) - T0 ))
  python3 -I -c 'import json,sys;r=json.load(open(sys.argv[1]));open(sys.argv[2],"w").write(r.get("result") or "")' \
    "$RAW" "$OUT/$J-text$TRY.txt" 2>/dev/null || : >"$OUT/$J-text$TRY.txt"
  if grep -qiE "usage limit|hit your [a-z0-9 -]*limit" "$RAW" "$OUT/$J-stderr$TRY.log" 2>/dev/null \
     && python3 -I -c 'import json,sys;sys.exit(0 if json.load(open(sys.argv[1])).get("is_error") else 1)' "$RAW" 2>/dev/null; then
    echo "usage limit" >&2; exit 75
  fi
  ERR=$(python3 -I "$HERE/judge_lib.py" check "$CASE" "$OUT/$J-text$TRY.txt" 2>&1 >/dev/null)
  if [ $? -eq 0 ]; then STATUS=ok; break; fi
  echo "judge try $TRY (rc=$RC, ${SECS}s): $ERR" >&2
done
python3 -I - "$OUT" "$STATUS" "$TRY" "$J" "$JMODEL" "$JEFFORT" <<'E'
import json, sys, glob
out, status, tries, j, model, effort = sys.argv[1], sys.argv[2], int(sys.argv[3]), *sys.argv[4:7]
cost = secs = turns = 0; tok = {}
for i in range(1, tries + 1):
    try:
        r = json.load(open("%s/%s-raw%d.json" % (out, j, i)))
    except Exception:
        continue
    cost += r.get("total_cost_usd") or 0; secs += (r.get("duration_ms") or 0) / 1000; turns += r.get("num_turns") or 0
    for k, v in (r.get("usage") or {}).items():
        if isinstance(v, int):
            tok[k] = tok.get(k, 0) + v
json.dump({"model": model, "effort": effort, "status": status, "tries": tries, "cost_usd": cost, "duration_s": secs, "num_turns": turns,
           "tokens": tok}, open("%s/%s-meta.json" % (out, j), "w"), indent=1)
print("judge %s: tries=%d cost=$%.3f %.0fs" % (status, tries, cost, secs))
E
rm -rf "$CLONE"
[ "$STATUS" = ok ]
