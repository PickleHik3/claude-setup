# Orchestration

How this setup splits work between models, and why. The evidence below comes from one person's
projects over about two weeks (roughly 25 logged Sonnet `fixer` runs and about 15 `fixer-opus`
runs, mostly an Android launcher plus a small web app). Treat it as a worked example, not a
benchmark; your stack and briefs will shift the numbers.

## The idea

The main session orchestrates. It plans, writes briefs, reads reports and merges. Everything that
costs a lot of context goes to a worker: reading unfamiliar code goes to a cheap read-only scout,
building goes to a worker in its own git worktree. The goal is the least usage and the smallest
main context that still gets the work right. A worker is worth it when it saves more reading than
its startup costs (about 10k tokens); small edits in files already in context stay in the main
session.

## The loop

```mermaid
flowchart LR
  A[Explore reads] --> B[Brief with base hash]
  B --> C[Worker in a worktree]
  C --> D[Report]
  D --> E[Read diff --stat and flagged hunks]
  E --> F[Merge]
  F --> G[Build and tests once]
  G --> H[Device or visual check]
  H -. miss .-> B
```

1. Explore answers "where is it and what does it do" and returns the conclusion with `path:line`.
2. The brief names the goal, files and anchors, constraints, what is known, verify commands and
   the report format, plus the base commit.
3. The worker checks the base, builds, verifies, commits and reports.
4. The main session reads the report and `git diff --stat`, then full hunks only where the report
   flags something or the work is geometry or layout.
5. After the merge, the project's build and tests run once into a log; Explore reports only the
   failures.
6. Anything visual is looked at by the main session, or by a checker on a device.

## The agents

| Agent | Model | Effort | Does |
|---|---|---|---|
| main session | Fable or Opus (the user's choice) | default | Plans, briefs, reviews, merges. |
| Explore | Haiku | medium | Read-only search; returns conclusions, spawns nothing. |
| `fixer` | Sonnet | medium | Default builder in its own worktree. |
| `fixer-opus` | Opus | medium | The same worker for the named cases below. |

Effort stays at each agent's default. For one hard task the main session passes `effort: high` on
the Agent call; text inside a brief does not change effort.

## Routing

`fixer` is the default for any specified change, at any size. `fixer-opus` is reserved for four
named cases. Investigation with an unknown cause is neither: it goes to Explore or to a
reproduction first, and the builder gets the cause in its brief. A cause is unknown only when
nothing in the code fits what the user described: their description is the reproduction, and a
likely cause that fits it goes straight to `fixer`.

| Task | Goes to | Evidence (anonymised) |
|---|---|---|
| Specified feature, any size: policy class plus wiring, several files, settings rows, docs | `fixer` | Dozens of runs in an Android launcher and a web app; nearly all passed, typically 20-70 tool calls and 60-130k tokens. A hand-over feature across a page, a policy and a server API merged unchanged. |
| Geometry or layout with a checkable spec (numbers, a wireframe, a parity test) | `fixer` | A status-bar row seam, a stacked editor with drag, a mockup-matched settings screen: passed, some with review fixes. A cursor glow shader with a JVM-checkable spec passed in 16 calls and was pixel-verified. |
| Graphics and latency work from traces | `fixer` | Five briefs (telemetry, an overlay experiment, a trace root-cause, a hint experiment, a shader prototype): five passes. It missed a whole-window repaint cost the brief did not name. |
| Bug with unknown cause | Explore or a reproduction, then `fixer` | Given an unknown cause, Sonnet diagnosed four of four in one round and refused to guess on a fifth, shipping a tagged log commit that settled it. |
| Specified change that needs review | `fixer`, then read the hunks | Misses were one level deeper than the brief: a cached rebuild skipped on the same card, a debug stack-frame index that assumed desktop frames, a SIGTERM that a process ignores. Fixed by the caller in about ten lines each. |
| Premise may be wrong | `fixer-opus` | Opus refused three wrong premises in a row on a rendering bug and proved a fourth from the evidence. Sonnet also found a false premise in the cheaper comparison, so use Opus when it is likely, not merely possible. |
| A fixer round already missed once | `fixer-opus` | A second attempt at the same task should change something: the model, or the brief with the miss named. (A design rule from the ledger's pattern, not a measured comparison.) |
| Replacing a renderer or pipeline | `fixer-opus` | A live blur renderer passed with review: the new effect's radius mapped to a different sigma than the old one (1.4x blurrier), found on the first screenshot. |
| Spec to be challenged | `fixer-opus` | It stopped at three contradictions in a layout spec and named them before building; on another run it found a flaw in the spec's fallback rule. |

Roughly: Sonnet passed or passed with review on almost every logged task, including the ones that
would previously have gone to Opus. The Opus runs were justified mostly by what they refused to
build, not by raw capability. One side-by-side on an investigation found no quality gap (Opus had a
longer write-up for 152k tokens against 131k).

## What the ledger taught about briefs

- Name the "all edits" scope explicitly. A worker told to "add" a lift stopped at the one function
  the code made look safe; the second round needed one paragraph.
- Spec errors are the caller's. A band specified in the wrong colour domain passed unit tests and
  looked wrong on the device. For render pipelines, require an assertion in the composited domain.
- "No allocation on per-frame paths" belongs in any brief where a helper returns arrays.
- When replacing a renderer, say "match the existing visual's numbers, not just its parameters".
- For code that runs in a sandbox, tell the worker to check each framework call against the
  sandbox's allowlist; two calls behaved differently there and only a live run showed it.
- Give the proportion of a glyph or layout in numbers; a picture alone produced half-height cards.
- Reproduced log lines in the brief made an arithmetic bug checkable in one round.
- A worker that checks your premise against the evidence is doing its job. Do not re-brief it with
  a new guess; give it a reproduction.
- A tool-call cap is worth stating: one run went to 69 calls on a six-file sandboxed change and
  still needed two review fixes. Set too low it costs more than it saves: by 2026-12-02, 29% of
  medium fixer-opus runs had reached a 100-call stop, and a stopped worker's resume is usually a
  cold one. The cap is now a note at 100 and a stop at 140, inside the 150-turn limit.

## The model gate

`hooks/model-gate.py` is a PreToolUse hook on `Agent` and `Workflow`:

- The main session may spawn any model except Fable. Fable is chosen by the user for the main
  session; a subagent, workflow agent or fork must not silently inherit it.
- A subagent may spawn only Explore, on Haiku, with no model override. Workers do not fan out;
  the main session decides what happens next.
- Nobody spawns `lead` (see "Why there is no lead"). The chain main, fixer, Explore is two deep,
  which is why the installer sets `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=2`.
- A Workflow is denied when a model is set to Fable in its script or input. From a session on
  Fable (or one whose model the gate cannot read) it is also denied unless every `agent(` call
  in the script names a model, because an agent with no model runs on the session's model.
- The gate fails closed: an error inside it denies the call, and the hook entry carries
  `onFailure: block` so a crash or a timeout blocks too.

The point is cost and predictability: nested agents multiply usage invisibly, and the main
session is the only place where the routing decision has the full picture.
`hooks/test_model_gate.sh` holds the cases.

`hooks/wait-loop-gate.py` is a PreToolUse hook on `Bash`: it denies an `until`/`while` loop that polls
with `pgrep` or with `grep -q` plus `sleep` (`pgrep -f` matches the loop's own command line, so it never
ends); `hooks/pkill-gate.py` denies `pkill -f` and `pgrep -f` patterns that match their own shell. Wait with
`run_in_background` or a foreground `timeout: 600000` instead.

`hooks/gradle-gate.py` is a PreToolUse hook on `Bash` for every session, main and subagents alike:
it denies a bare `./gradlew` build and sends it to `bin/gradle-slot`, a flock ledger of a few
machine-wide build slots (3 by default). It exists because on 2026-12-03 about six builds from
parallel sessions' worktrees ran at once on the 32-core build host (load 42 to 53, swap full,
each asking for 12 workers and 6 GB of heap), a small compile took about 10 minutes, and a worker
killed its own "stuck" compile. The main session's post-merge builds compete as much as workers'
do, so it is gated too. `--version`, `--help` and `--status` pass; `--stop` is denied everywhere,
because it kills every session's daemons mid-build. A waiter queues with no time limit: builds
are short, unlike device leases, so there is no BLOCKED rule.

## Why there is no lead

From 2026-11-10 to 2026-11-23 an Opus `lead` agent sat between the main session and the fixers:
it took one wave, briefed fixers one at a time, checked them and reported once. The idea was that
the main session would stop paying to read every fixer's report. `cc-usage` data over those two
weeks (61 lead waves with 213 fixer tickets, against 348 tickets the main session briefed
directly, across four profiles) showed it did not pay:

| Per ticket | Through a lead | Main → fixer |
|---|---|---|
| Fixer | $1.44 | $1.30 |
| Lead | $2.19 | – |
| Main session briefing and reviewing* | $0.42 | $1.33 |
| **Total** | **$4.05** | **$2.63** |
| Median wall time | 16.8 min | 8.3 min |

\*Main-session turns within 5 minutes before a worker started or 15 minutes after it ended,
each turn assigned to the nearest worker; an estimate.

- The lead cost more than the work it supervised: a median 64% of each wave's cost.
- It saved the main session about $0.91 per ticket and added $2.19.
- Whole sessions agree: main-session cost per fixer ticket was $2.13 with leads and $2.08
  without, and the main context per turn was no smaller (median 256k tokens read against 227k).
- A lead runs fixers one after another, so a ticket took twice as long as parallel direct
  briefs.
- Quality could not be compared: 86% of lead-run tickets had no recorded outcome.

`cc-usage report` keeps its "Lead waves" table for this
history; the agent file is gone and the gate denies `lead`.

## Resuming workers

Decided 2026-11-23, from the transcripts of 2026-10-24 to 2026-11-23 and the Claude Code docs
(prompt-caching, sub-agents, settings reference):

- A subagent's prompt cache lives 5 minutes; the main session's lives 1 hour on a subscription.
  A resumed worker keeps its full history, so a resume after 5 idle minutes rewrites all of it at
  1.25x input, against 0.05x for a cache read on Opus 5.5 and Sonnet 5.5.
- Of 69 `fixer-opus` resumes, 57% came after the cache expired (median idle 8.8 min, median
  context 223k): the merge review, build and suite ran before the fix-up was sent. `fixer`
  resumes were 24% cold (median idle 0.4 min). A cold first request cost $1.13 against $0.07 warm
  on `fixer-opus`. Requests after a resume cost about twice a first-run request (larger context).
- Not adopted: the 1-hour cache for subagents (`subagentPromptCacheTtl`, or `cacheTtl` in an
  agent's frontmatter). Workers write constantly and idle rarely; 1-hour writes at 2x would have
  cost about $192 more on `fixer-opus` and $115 on `fixer`, against at most ~$100 and ~$30 saved.
- Adopted: fix-ups go to a worker before the long checks; fixers write a handoff before every
  report (about $0.01 of output each), to the session scratchpad, so a cold worker can be replaced
  by a fresh one briefed from it; `hooks/resume-gate.py` reports idle time, context and rewrite
  cost before a cold resume, and denies the first send only when a handoff exists and the context
  is 60k or more. A second send goes through: the main session decides, because a cold resume is
  still right when the follow-up needs what the handoff leaves out. A denied send costs one main
  turn (a few cents); a hard block was rejected because some workers write no handoff.
- Added 2026-12-02, when Claude Code moved auto-compaction to about 400k tokens: "retire a worker
  when it compacts" stopped bounding a reused worker. Since 2026-11-15, 29% of `fixer-opus`
  requests ran above 200k and cost $545 of its $1,431. `resume-gate` now treats a warm worker of
  200k or more like a cold one: one denied send when a handoff exists, numbers as context when
  not.
- The handoff follows "Handoff artifact" in mattpocock's dictionary-of-ai-coding: written for a
  reader with no context and no way to ask, with decisions and their reasons so the next worker
  does not reopen them, and claims to check against the code.

## Worktree pitfalls

- With the default base, a worker's worktree can be cut from origin rather than the session's
  local HEAD, so it starts behind. Every brief names the expected base hash. The worker runs
  `git merge-base --is-ancestor <hash> HEAD` and stops if it fails, or fast-forwards with
  `git merge --ff-only <hash>` when the brief allows that. When it matters, create the worktree
  yourself at the base and spawn the worker without isolation, told to work in that path.
- The session's cwd can silently reset to the main checkout after a background command. Use
  `git -C <path>` in background chains and never switch branches in a shared checkout.
- A worker that stops with no commits loses its worktree. Continue it with a fresh spawn, not a
  message, or it will edit the main session's tree.
- One worker per seam: one file, one view hierarchy, one hook. Parallel workers only on disjoint
  modules.
- An isolated worker's worktree is cut in the repository of the main session's cwd at spawn
  time, and git outside that worktree is refused. A brief for another repository goes out after a
  `cd` into that repository, and names only the base hash; a worktree path made beforehand by
  the main session is unreachable to it.

## Keeping the ledger

Record every worker's outcome with `cc-usage outcome` in the main session, right after its merge
review and before the next brief; `/wrap-up` records any the session missed. Separately, log every worker outcome in a private file: `$CLAUDE_LEDGER` if set, else
`~/.claude/model-performance.md`. One line each: date, agent, effort, task kind, pass / pass with
review / fail, what it missed, tokens and calls. Keep it outside the repo. Routing rules in
`CLAUDE.md` should change when the ledger changes, for example when Sonnet fails a kind of task
the table says it handles, or passes one that the table reserves for Opus.

## Codex jobs

`bin/cx` runs three kinds of job on the Codex CLI with a standard brief: a code review before a
merge, a goal-level device check, and creative assets. Decisions:
- The merge of a worker branch is blocked by `hooks/review-gate.py` until a stamp exists for its
  head sha (`~/.local/state/cx/stamps/`). The review uses Codex's built-in review, told not to
  build, so it does not fight the main session for the gradle daemon; it looks for gaps a compile
  cannot see.
- When Codex is out of its 5-hour or 7-day window (`cx` exits 75), a review falls back inside `cx review`
  to a read-only headless Claude on a second profile, then on the default one; only when all three
  are out (exit 75) the main session runs Claude Code's built-in `code-review` skill, then `cx stamp`;
  a device check falls back to the `device-checker` subagent.
- The fallback reviewer is Opus at high effort, set from the benchmark in `bench/cx-review`: it came
  closest to Codex (recall 33% against 37%, 88% of findings real against 89%), while Sonnet at high
  and medium effort had 50% and 35% of their findings judged real. A second judge (Fable) agreed on
  92% of findings, with no sign of the Opus judge favouring Opus.
- A creative job that hits the limit is queued (`QUEUED`) and reported, never given to another
  model: the point of using Codex there is its image generation.
- The device-checker model and effort are constants in `cx`, set from the benchmark in
  `android/skills/android-control/bench/device-checker`.
