---
name: delegating
description: Briefing a worker and merging its branch - the parts of a brief, the base-hash and worktree rules, the review before a merge and the checks after. Use before spawning fixer or fixer-opus, and before merging a worker's work.
---

# Sizing a round

Most of a round's time is rework: a worker cannot see the screen or the rest of the plan, so what
the brief leaves out comes back as a review or device finding and another 20 to 30 minute round.

- **Map the live path first.** Before a scout or a brief names files, find the call that chooses
  the implementation for the user's case (a flag, a mode, an edition) and name that side. One
  grep; a scout sent to the wrong side costs a whole run.
- **A screen gets a state table before any brief**: entry, every way out (each Back step, Done),
  what is selected when nothing is, rotation and short windows, keyboard up, the accessibility
  targets. The table goes in the spec; a row left blank is a question for the user, asked now.
- **One deliverable per brief**: one thing the user could try. A list of more than three
  deliverables, or one a fixer cannot finish inside its 140 tool calls, is two briefs.
- **Look before stacking.** After a wave that changes what a screen shows or how it is touched,
  run the project's device smoke (or one device-checker pass) before the next wave goes on top.
- **Tell the user the clock.** When a round will pass about an hour of wall time, say so before
  starting and offer the smaller first slice they could try sooner.

# Briefs

Goal · why: what the user reported or wants, in their words, so the worker can judge cases the
brief does not cover · files in scope with the method names and line numbers to edit (verified at the base
commit) · constraints · what is known, including the cause for a fix · verify commands to run (or
"per AGENTS.md") · report format · handoff path: `<scratchpad>/handoffs/<branch>.md` (the
session's scratchpad directory, written out in full; fixers write a handoff there before every
report).

- One goal per brief. Builders build: cause-finding goes to Explore or a reproduction first. When
  the cause is unclear or one fix has already missed, reproduce it and put that in the brief.
- State the goal and the method separately; the worker stops and reports if they contradict.
- Media stays with this session; the brief carries the numbers or timeline read from it.
- Scouts miss callers made by method reference and by reflection: say so in a scout's brief, and
  check a "never called" before a builder relies on it. Give a scout a report path
  (`<scratchpad>/handoffs/scout-<topic>.md`) for anything a later brief will cite; it writes the
  findings there and returns a summary.
- Verify commands come from the diff, not from memory: name the project's test picker
  (`scripts/touched-tests.sh` where it exists) so the tests that drive the changed code run, not
  only the packages the brief's author thought of.
- A part of the spec left for a later round is written in the brief under "Not in this round",
  with the round that takes it.
- If a worker cannot pin a runtime cause, it commits temporary tagged logging as its own commit;
  this session builds that branch, reproduces once, captures the tagged lines and sends them back.
  The fix goes on top and the log is reverted, never merged.

# Worktrees and merging

1. Commit before delegating. With the default base, a worker's worktree can be cut from origin
   rather than this session's local HEAD, and the session's cwd can silently reset to the main
   checkout after a background command. Every brief names the expected base hash and tells the
   worker to stop if `git merge-base --is-ancestor <hash> HEAD` fails. A fixer with no commits
   yet moves its worktree onto the base first (`git reset --hard <hash>`), since the worktree is
   cut from wherever the shared branch is at spawn time. When it matters, create the worktree
   yourself (`git worktree add -b <branch> <path> <base>`) and tell the worker to work in that
   path and create no other.
2. A worker that stops with no commits loses its worktree; continue it with a fresh spawn, not
   SendMessage, or it edits this session's tree.
3. One worker per seam (one file, one view hierarchy, one hook); parallel workers only on disjoint
   modules.
4. Before merging, read the worker's report and `git diff --stat`, and start `cx review` in the
   background at once (Codex reviews while you read; see "Codex jobs"). Real findings go to the
   worker as one fix-up together with yours (which ones count: "Reading a review" below). A review takes several minutes, so the worker is
   often cold by then and `resume-gate` will offer the handoff route. Read the full hunks only where
   the report flags something ("outside the brief", "verify first", a failed or skipped check) or
   for geometry and layout work. For code that was moved, compare each moved method with its
   body at the base mechanically; every difference should be a field or call that changed owner.
   Say in the merge what you read.
   When the base branch has moved since the worker's base, merge it into the worker's branch in
   its worktree (`git -C <worktree> merge <current branch>`) before the project's merge gate.
5. After merging, run the project's build and its full unit suite once per round into a log,
   through the Gradle slot ledger with `run_in_background` (a suite script as `gradle-slot --run
   --slots 2 -- <script>`; see "Gradle slots")
   (workers run only the test classes they touched; the review names missing tests); have Explore
   report only the failures. Then remove the worktree and branch (`/wrap-up` does this at session end).
- Stay on the branch a shared main checkout is on, and address other worktrees with `git -C
  <path>` in background chains.

# Gradle slots

`gradle-slot <gradle args>` stands in for `./gradlew`: it holds one of a few machine-wide slots
(3 by default; `$GRADLE_SLOTS` or `~/.config/gradle-slots/slots`) while the build runs, so
parallel sessions and workers stop starving each other of cores and heap. `hooks/gradle-gate.py`
sends a bare `./gradlew` back to it. Daemons stay warm; the ledger counts builds, not daemons.
- Queued time counts toward the Bash tool's 10-minute limit: builds and suites that may queue run
  with `run_in_background`.
- A worker reporting a stuck build is answered from `gradle-slot --status` (holders, their
  worktrees, how long they have held), not by killing anything.
- Scripts that call `./gradlew` themselves bypass the hook: run them under `gradle-slot --run`,
  or have the project script call `gradle-slot`. Builds started by hand outside it are not
  counted.
- `workers.max` and `-Xmx` stay in each project's `gradle.properties`; with N slots, keep
  N x `workers.max` near the core count.

# Codex jobs

`cx` hands a job to the Codex CLI with a standard brief. Each prints its report path; exit 0 ok,
75 usage limit (it prints the window, the reset time and the fallback; for `cx review`, every
reviewer is out), 1 other failure.
`cx limits` shows the 5-hour and 7-day use; a job does not start at 98% or more.
- **Review**: `cx review <worktree> --base <current branch> --brief FILE`, in the background;
  the brief (saved to a file when it was written) tells the reviewer what was asked and what was
  left for a later round, so it reports gaps in this round only.
  It reads the diff for what a compile and the tests miss, and never builds (the gradle daemon is
  shared and you build after the merge). The first line of `review.md` is
  `VERDICT: merge|fix-first|reject` (when a `VERDICT:` line is missing, as with Codex's built-in review in markdown or JSON, any P0/P1 finding means fix-first and P2/P3 only means merge). `hooks/review-gate.py` denies merging a worker branch with no
  stamp for its head commit; `cx review` writes one, and new commits need a new review.
  Reviewers, in order: Codex; when Codex is out, a read-only headless Claude (Opus, high effort;
  `CX_REVIEW_MODEL`, `CX_REVIEW_EFFORT`) on a second Claude profile (`CX_CLAUDE_LIB_DIR`, skipped
  when absent), then on the default profile. `reviewer:` in the output and in the stamp says who
  ran. Exit 75 means every reviewer is out: run the built-in `code-review` skill at medium on the
  branch, save its findings to a file, and `cx stamp <worktree> --report FILE --verdict merge|fix-first|reject`. The gate lets a
  `merge` verdict through and denies `fix-first` and `reject`. A merge that needs no review (docs only, a revert):
  `cx stamp <worktree> --kind skip --reason TEXT`.
- **Reading a review**: check each P0/P1 (blocker/major) finding against the code, then send it
  to the worker as must-fix; in a blind benchmark of past branches 85-90% of Codex's held up.
  P2/P3 are judgement calls: fix them when cheap, note them otherwise. Allow one fix-up round per
  review: when the re-review only raises new edge cases, stop and give the user the triage, since
  stamping a merge over a `fix-first` verdict is the user's decision, not this session's. A cheaper
  review model is no saving: Sonnet-class reviewers found half as much and half or more of their
  findings were not real, so each one sends a worker after a non-issue (`bench/cx-review`).
- **Device check**: after the build, `cx device <brief.md>` (Codex drives the phone faster than
  Claude; model and effort are constants at the top of `cx`). `cx` sends the brief as written, so
  the brief asks for a still of each check's precondition before any FAIL, and for whether the
  setup or the behaviour failed. On exit 75 spawn the `device-checker` subagent with the same brief.
- **Assets** (images, icons, glyphs, GIFs): write the brief from `bin/cx-prompts/asset-brief.md`
  and always keep its "Prompt for manual generation" section (the fallback when Codex is out),
  then `cx asset <worktree> <brief.md> --base <ref>`. Codex commits on the branch; the head is
  stamped as an asset commit only when the branch was already reviewed (or held no commits
  beyond the base) before the run, otherwise it still needs `cx review`. On a limit nothing is generated: `QUEUED` is written beside the
  report with the brief path and reset time, and you tell the user. No other text or code model stands in.
  Order for images: Codex first; when Codex is out and the brief has the manual-prompt section,
  `cx asset` automatically generates 2 candidates with NanoGPT (`cx image`, 100 free a day, `--no-nano`
  skips; they land in `<out>/generated/<model>-<n>.png`; JPEG/WebP responses are converted with ImageMagick and still need resize and commit; `cx image --model` picks another model); or `--manual` for ChatGPT
  by hand. Only the prompt text goes to NanoGPT, no repo files. To use ChatGPT's own image generation: put a "Prompt for manual
  generation" section in the brief and run `cx asset <worktree> <brief.md> --base <ref> --manual`.
  It prints the paste-ready prompt; the user generates the image on chatgpt.com and downloads it on
  a machine listed in `~/.config/cx/image-sources.json`. Then `cx collect <out>` copies the newest new image(s) (only files
  newer than the request; `--from`, `--count`, `--since`) into `<out>/collected/` and prints source,
  size and pixel dimensions. No stamp: you look at the image, resize and commit it, or brief a worker.

# Resuming a worker

A worker's prompt cache lasts 5 minutes from its last request. Within it a resume is cheap; after
it the resume rewrites the worker's whole context (about 25x a warm resume: ~$1.10 for a 220k
fixer-opus, ~$0.45 for a 150k fixer).
- Send a fix-up as soon as the report and diff show it is needed, before the build, the full suite
  and any other long check; merge after the worker's second round.
- When `resume-gate` denies a message to a cold worker, choose: a fresh worker (same agent, or a
  different model) briefed with the handoff path and the follow-up, when the handoff covers what
  the follow-up needs; or the same message again to resume, when the follow-up depends on what the
  worker read and the handoff leaves out. Record a fresh worker with `--retry-of <first id>`.
- A worker that stopped with no commits is always continued fresh (step 2 above).
- `resume-gate` also stops the first message to a warm worker whose context has grown large: the
  same choice as above, since every request re-reads that context and compaction comes late.

# Recording the outcome

Right after the merge review of each worker (step 4 above), before briefing the next one, run
`cc-usage outcome <agent-id> pass|review|fail --kind <kind>` from this session's Bash (review =
passed after you fixed something; fail = not merged as it was). Give `--missed` when it failed,
and `--retry-of <first id>` on a re-brief, so a retry's cost counts toward its task. Use `--pair` to tie two workers given the
same task to compare models. The agent id is in the worker's completion notice; a unique prefix
works. Written comparisons still go in the markdown ledger.
