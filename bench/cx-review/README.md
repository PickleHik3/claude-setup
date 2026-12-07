# cx-review bench

Compares code reviewers for `bin/cx review`: Claude models and effort levels against Codex, on past
branches of one repo, scored by a blind judge. It chose the Claude reviewer `cx review` falls back to
when Codex is out (see Results). Each Claude run is headless `claude -p` with the same prompt as
`cx review` (`bin/cx-prompts/review.md` plus the base sha) and read-only tools (`Read, Grep, Glob,
Bash(git:*)`; Write and Edit are absent), in a `git clone --shared` of the repo at the case's head,
with every `CLAUDE*` and `ANTHROPIC_*` variable unset. A Codex run is `codex exec review` in the same
clone, as `cx review` runs it; `codex_norm.py` turns its P0-P3 list into the bench's format.

## Measures
Per config (model x effort), over cases and repeats: real findings found by severity, recall against
the union of real findings, false findings, precision (share of findings judged real), major+
precision (share of the findings the reviewer itself rated blocker/major, P0/P1 for Codex, judged
real), whether the VERDICT matches the case's truth, and median/total cost, time and tokens. Codex's
original reviews are a reference row, not ground truth.

## Cases
`cases.py` reads cx's state (`~/.local/state/cx/stamps` and `.../review/*`) for reviews of worker
branches of the repo in `BENCH_REPO`. Base is the parent of the oldest commit in Codex's first
`git log BASE..HEAD` output (or the sha it used). It picks the 5 largest fix-first reviews with a P0/P1
finding plus 1 large merge review with none and writes `cases.json`, which holds local paths and review
text and so stays out of git. Diffs over 6000 lines (`CASE_MAX_LINES`) are skipped (merged branches
inflate them) and only one review per branch counts (re-reviews are near-identical). cx does not
store the worker brief, so `brief` is null.

## Run
    export BENCH_REPO=/path/to/repo           # the repo the cases come from
    python3 -I cases.py
    ./run.sh CASE MODEL EFFORT REP            # one run -> runs/CASE/MODEL-EFFORT-rREP/; MODEL codex runs Codex
    ./matrix.sh [-j 3] [-c "case ..."]        # all cases x BENCH_CONFIGS x BENCH_REPS; rerun to resume
    python3 -I codex_norm.py                  # after Codex runs
    python3 -I pool.py CASE                   # anonymised pool + private pool-key.json
    ./judge.sh CASE                           # blind adjudication -> judgement.json
    python3 -I score.py                       # results.md
    BENCH_JUDGE_MODEL=M BENCH_JUDGE_TAG=T ./judge.sh CASE   # a second judge -> judgement-T.json
    BENCH_JUDGE_TAG=T python3 -I score.py     # results-T.md
    python3 -I agree.py T                     # agreement between the two judges, self-preference check

Env: `BENCH_ACCOUNT` (`lib`: `CLAUDE_CONFIG_DIR=~/.claude_lib`, the default; `own`: the default
profile), `BENCH_CONFIGS` (`"model effort;model effort"`), `BENCH_REPS` (2), `BENCH_CAP_MIN` (30),
`BENCH_JUDGE_CAP_MIN` (40), `BENCH_JUDGE_MODEL` (claude-opus-5-5), `BENCH_JUDGE_EFFORT` (high),
`BENCH_WORK` (clone dir, default `~/.cache/cx-review-bench`). A timeout is recorded as status
`timeout`; a usage-limit answer stops the matrix (exit 75), and a rerun resumes it. A review with text
before its `VERDICT:` line still counts; the text is cut and `preamble` is set in meta.json. Run
pool.py and judge.sh once per case after all its runs finish: absolute paths are cut to repo-relative
in the pool (they would name the reviewer), and re-pooling after new runs changes the ids, so
re-judge after.

## Results (2026-12)
Six large branches of one Android app, 2 reps per Claude config, 7 fresh Codex runs; judge
claude-opus-5-5 high, cross-checked by claude-fable-5-2 high.

| reviewer | recall | precision | major+ precision | real blocker/major per run | false per run | cost per run | time |
|---|---|---|---|---|---|---|---|
| Codex (gpt, medium) | 37% | 89% | 85% | 2.7 | 0.6 | subscription | 239s |
| claude-opus-5-5 high | 33% | 88% | 100% | 1.7 | 1.0 | $2.27 | 307s |
| claude-opus-5-5 medium | 22% | 72% | 100% | 1.2 | 2.1 | $1.26 | 144s |
| claude-sonnet-5-5 high | 17% | 50% | 74% | 0.6 | 4.1 | $0.41 | 90s |
| claude-sonnet-5-5 medium | 9% | 35% | 42% | 0.3 | 4.3 | $0.17 | 38s |

The two judges agreed on 92% of 504 findings (Cohen's kappa 0.82), ranked the reviewers the same way,
and showed no self-preference: the Opus judge rated Opus-written findings real 1 point more often than
the Fable judge, against 4 points for Codex and 2 for Sonnet. Decision: `cx review` falls back to Opus
high; there is no cheaper Sonnet tier, since half or more of Sonnet's findings were not real and
would send workers after non-issues.

## Known limits
- The judge sees finding text, which may still carry style cues of a reviewer; ids are only shuffled.
- Truth is the judge's call, so the verdict score depends on it; "unsure" groups count as neither.
- In the 2026-12 judging, Codex's original findings reached the judge without their file location
  (fixed since); that can only have lowered the reference row, not the fresh runs.
- Small sample (6 cases); one repo; large diffs only; past branches, no worker brief.
- Reads are not confined to the clone (Read works on any path); Bash(git:*) allows any git command
  in the clone, whose origin remote is removed.
