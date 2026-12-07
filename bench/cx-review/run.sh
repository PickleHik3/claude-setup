#!/usr/bin/env bash
# One review run, the way the cx fallback will run it (headless claude -p, read-only):
#   run.sh CASE MODEL EFFORT REP     MODEL codex runs `codex exec review` the way cx review does
# Writes runs/CASE/MODEL-EFFORT-rREP/{review.md,result.json,stderr.log,status,meta.json}.
# status is ok | fail | timeout. Exit: 0 ok/timeout recorded, 1 fail, 75 usage limit hit.
# Env: BENCH_CAP_MIN (default 30), BENCH_WORK (clone dir), BENCH_REPO,
#      BENCH_ACCOUNT lib (CLAUDE_CONFIG_DIR=~/.claude_lib, default) | own (the default ~/.claude profile).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
CASE="${1:?case}"; MODEL="${2:?model}"; EFFORT="${3:?effort}"; REP="${4:?rep}"
CAP_MIN="${BENCH_CAP_MIN:-30}"
ACCOUNT="${BENCH_ACCOUNT:-lib}"
case "$ACCOUNT" in lib|own) ;; *) echo "BENCH_ACCOUNT must be lib or own" >&2; exit 2;; esac
REPO="${BENCH_REPO:?set BENCH_REPO to the repo the cases come from}"
WORK="${BENCH_WORK:-$HOME/.cache/cx-review-bench}"
OUT="$HERE/runs/$CASE/$MODEL-$EFFORT-r$REP"
mkdir -p "$OUT" "$WORK"
rm -f "$OUT/status" "$OUT/codex-final.md"

read -r BASE HEAD < <(python3 -I -c '
import json,sys
c=[x for x in json.load(open(sys.argv[1])) if x["id"]==sys.argv[2]]
print(c[0]["base"],c[0]["head"]) if c else sys.exit(2)' "$HERE/cases.json" "$CASE") || { echo "no such case $CASE" >&2; exit 2; }

CLONE="$WORK/$CASE-$MODEL-$EFFORT-r$REP"
rm -rf "$CLONE"
if ! git clone -q --shared --no-checkout "$REPO" "$CLONE" 2>"$OUT/stderr.log" \
   || ! git -C "$CLONE" remote remove origin 2>>"$OUT/stderr.log" \
   || ! git -C "$CLONE" checkout -q --detach "$HEAD" 2>>"$OUT/stderr.log"; then
  echo fail >"$OUT/status"; echo "clone failed" >>"$OUT/stderr.log"; exit 1
fi

# Same prompt cx review builds, plus the base sha and the brief when the case has one.
python3 -I - "$HERE" "$ROOT" "$CASE" "$BASE" >"$OUT/prompt.md" <<'E'
import json, sys
here, root, case, base = sys.argv[1:5]
c = [x for x in json.load(open(here + "/cases.json")) if x["id"] == case][0]
p = open(root + "/bin/cx-prompts/review.md").read()
if c.get("brief"):
    p += "\n\nBrief the worker was given:\n\n" + c["brief"]
print(("Review the changes on this branch against %s: the commits in `git log %s..HEAD` "
       "and the diff `git diff %s...HEAD`.\n\n" % (base, base, base)) + p)
E

# Drop every CLAUDE*/ANTHROPIC session variable this session leaks; CLAUDE_CONFIG_DIR is set per account.
UNSET=(-u CLAUDE_CONFIG_DIR)
for v in $(env | sed -n 's/^\(CLAUDE[A-Za-z0-9_]*\|ANTHROPIC_[A-Za-z0-9_]*\)=.*/\1/p'); do
  [ "$v" = CLAUDE_CONFIG_DIR ] || UNSET+=(-u "$v")
done
SETENV=(); [ "$ACCOUNT" = lib ] && SETENV=(CLAUDE_CONFIG_DIR="$HOME/.claude_lib")

T0=$(date +%s)
if [ "$MODEL" = codex ]; then
  # As cx review: read-only sandbox, events to codex.jsonl, final message to codex-final.md.
  ACCOUNT=codex
  ( cd "$CLONE" && timeout --kill-after=20 "${CAP_MIN}m" \
    env "${UNSET[@]}" codex exec review -c 'sandbox_mode="read-only"' \
      -c "model_reasoning_effort=\"$EFFORT\"" --json -o "$OUT/codex-final.md" - \
    <"$OUT/prompt.md" >"$OUT/codex.jsonl" 2>>"$OUT/stderr.log" )
else
  ( cd "$CLONE" && timeout --kill-after=20 "${CAP_MIN}m" \
    env "${UNSET[@]}" "${SETENV[@]}" \
    claude -p --model "$MODEL" --effort "$EFFORT" --output-format json --strict-mcp-config \
      --no-session-persistence \
      --restricted --permission-mode dontAsk \
      --tools "Read,Grep,Glob,Bash" --allowedTools "Read" "Grep" "Glob" "Bash(git log:*)" "Bash(git diff:*)" \
      "Bash(git show:*)" "Bash(git status:*)" "Bash(git blame:*)" "Bash(git grep:*)" "Bash(git ls-files:*)" \
      "Bash(git rev-parse:*)" "Bash(git merge-base:*)" "Bash(git cat-file:*)" "Bash(git branch --show-current)" \
    <"$OUT/prompt.md" >"$OUT/result.json" 2>>"$OUT/stderr.log" )
fi
RC=$?
SECS=$(( $(date +%s) - T0 ))

python3 -I - "$OUT" "$RC" "$SECS" "$CASE" "$MODEL" "$EFFORT" "$REP" "$ACCOUNT" <<'E'
import json, os, re, sys
out, rc, secs, case, model, effort, rep, account = sys.argv[1:9]
rc, secs = int(rc), int(secs)
status, text, r = "fail", "", {}
if model == "codex":
    # No result.json: the final message is the review; usage comes from turn.completed events.
    u = {}
    try:
        for ln in open(out + "/codex.jsonl", errors="replace"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("type") == "turn.completed":
                for k, v in (d.get("usage") or {}).items():
                    u[k] = u.get(k, 0) + (v or 0)
            elif isinstance(d, dict) and ("error" in str(d.get("type", "")) or d.get("type") == "turn.failed"):
                open(out + "/stderr.log", "a").write(json.dumps(d) + "\n")
        text = open(out + "/codex-final.md").read() if os.path.exists(out + "/codex-final.md") else ""
    except OSError:
        pass
    r = {"result": text, "is_error": not text.strip(), "usage": {
        "input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
        "cache_read_input_tokens": u.get("cached_input_tokens", 0),
        "cache_creation_input_tokens": u.get("cache_write_input_tokens", 0)}}
else:
    try:
        r = json.load(open(out + "/result.json"))
        text = r.get("result") or ""
    except Exception:
        pass
# A review counts if any line starts with VERDICT:; text before it (a progress note) is cut from
# review.md, whose first line score.py reads as the verdict, and counted as a preamble in meta.json.
m = re.search(r"^VERDICT:", text, re.M)
preamble = bool(m) and bool(text[:m.start()].strip())
if m:
    text = text[m.start():]
if rc in (124, 137):
    status = "timeout"
elif rc == 0 and r and not r.get("is_error") and m:
    status = "ok"
# Claude's wording: "You've hit your 5-hour limit · resets ...", also weekly, Opus and session limits.
LIMIT = re.compile(r"usage limit|hit your [\w -]*limit|limit reached|rate.?limit", re.I)
limit = status == "fail" and (rc != 0 or bool(r.get("is_error"))) and bool(LIMIT.search(text + open(out + "/stderr.log").read()))
open(out + "/review.md", "w").write(text.lstrip() if text else "")
u = r.get("usage") or {}
json.dump({"case": case, "model": model, "effort": effort, "rep": int(rep), "status": status,
           "account": account, "usage_limit": limit, "preamble": preamble, "rc": rc, "wall_s": secs,
           "cost_usd": r.get("total_cost_usd", r.get("cost_usd")), "duration_ms": r.get("duration_ms"),
           "num_turns": r.get("num_turns"),
           "tokens": {k: u.get(k, 0) for k in ("input_tokens", "output_tokens",
                      "cache_creation_input_tokens", "cache_read_input_tokens")}},
          open(out + "/meta.json", "w"), indent=1)
open(out + "/status", "w").write(status + "\n")
print("%s %s %s r%s: %s rc=%d %ds" % (case, model, effort, rep, status, rc, secs))
sys.exit(75 if limit else 0 if status in ("ok", "timeout") else 1)
E
EXIT=$?
# codex exec review writes its own P0-P3 list, not a VERDICT line: convert it, then the run counts.
if [ "$MODEL" = codex ] && [ "$EXIT" = 1 ]; then
  python3 -I "$HERE/codex_norm.py" "$OUT" >/dev/null && grep -qx ok "$OUT/status" && EXIT=0
fi
rm -rf "$CLONE"
exit $EXIT
