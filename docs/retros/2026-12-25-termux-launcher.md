# Retro: termux-launcher, 2026-12-25

Session `c50d9333-aa57-4e2e-8c0a-a8d5261f5e9a`, project termux-launcher. The work it looks back on:
removing the old Dock, status bar and layout code (about 211,000 lines net), 32 hours, about 4,000
tool calls and 20 review rounds. The user took up findings 1, 2, 3, 6, 7 and 8, and they are applied.
Findings 4 and 5 were not picked and stay open.

## 1. Release notes were losing lines (automated checks)

- **Evidence:** nine of the 362 `Notes:` lines since v2.0.0-pre.12 would have been missing from the
  next release's notes. Git reads trailers from a message's last paragraph only, so a blank line after
  `Notes:`, or a `Refs #N` beside it, hides the line. Only a memory file said so.
- **Change:** `scripts/release-notes-lines.sh` in termux-launcher finds the line anywhere in the
  message, with a test (`scripts/test_release_notes_lines.sh`). The memory file is deleted.
- **Status:** applied, merged as `98b7d7ea26` in termux-launcher.

## 2. Nothing caught code left unused (automated checks)

- **Evidence:** roughly 24 of 76 review findings were dead code or comments about removed code. Two
  sessions each built their own way to find it, one of them in a temporary folder only.
- **Change:** `UnusedCodeTest` with `CodeReach` follows the compiled app from its manifest, resources
  and native code, and fails on what nothing reaches. It runs with the contract tests, so in every
  merge, in about 4 seconds. What was unused before (2,036 members) is on a list,
  `app/src/test/resources/unused-code.txt`, meant only to shrink.
- **What the review added:** the first version counted every method of an activity, view or fragment as
  used, and reported fields whose value the compiler copies. Both were found by the reviewer, not by
  the planted cases, which had only tried ordinary classes.
- **Status:** applied, merged as `97ec0d95bf` in termux-launcher.

## 3. Android lint was set up but never ran (automated checks)

- **Evidence:** `app/build.gradle` said a new finding fails the build, but no script or CI job ran
  lint. It had 1,080 findings outside its baseline, so its result said nothing.
- **Change:** `lintDebug` runs in the nightly CI job after the unit tests, on errors only, with unused
  resources counted as errors. A red night stops a pre-release cut.
- **What it found at once:** three calls Android 8 does not have (another session was fixing them), and
  a leftover diagnostic line that would crash the launcher on Android 8 and 9. The regenerated baseline
  had recorded that last one as known; the reviewer found it by reading the baseline's entries against
  the code. A new baseline needs that reading before it is trusted.
- **Status:** applied, merged as `f0a3bda619` in termux-launcher; its first CI run was green.

## 4. The update test is not in the repo (automated checks)

- **Evidence:** changing 139 settings on an old build and then updating it exposed a fault in the
  Monochrome icons that the full suite and the reviews had missed. The script for it was a temporary
  one.
- **Proposed change:** a command in termux-launcher's `scripts/app-driver.sh`, used for the "Upgrade
  install" step of `docs/agents/releasing.md`.
- **Status:** not picked by the user; open.

## 5. Reading one very large class fills the context (tool economy)

- **Evidence:** `TermuxActivity.java` is 29,425 lines. Commands that touched it gave 37% of all command
  output, and the session was summarized 62 times. A session also starts at about 53,000 tokens.
- **Proposed change:** a small script that prints one method by name, in place of guessed line ranges;
  and, on the user's side, turning off connectors that a project does not use (effect not measured).
- **Status:** not picked by the user; open.

## 6. The merge script could report success without merging (automated checks)

- **Evidence:** run from a branch's own worktree, `scripts/merge-gated.sh` said "nothing to merge" and
  exited 0. It happened once.
- **Change:** it refuses to merge a branch into itself (exit 64) and says which checkout to run it from,
  with a case in `scripts/test_merge_gated.sh`.
- **Status:** applied, merged as `9138558b94` in termux-launcher.

## 7. Phone checks came up too late (coding standards)

- **Evidence:** the plan wanted a check on the developer's phone after each step, while
  `docs/agents/testing.md` says an emulator pass is enough. The question was asked only at the end.
- **Change:** a section in `docs/agents/testing.md`, "When a check needs pong", in the user's terms: an
  agent may ask for the phone with the reason, the user decides, and an emulator stands in when the
  phone is not free. Hazard 4 of `AGENTS.md` points to it.
- **Status:** applied with the user's changes, merged as `af33e8592b` in termux-launcher.

## 8. The session was blocked on slow commands (tool economy)

- **Evidence:** 222 commands of over two minutes came to about 15 hours, 83 of them plain foreground
  sleeps of over a minute, five hours in all. The user cannot be answered while one runs.
- **Change:** `hooks/wait-loop-gate.py` refuses a foreground `sleep` over 60 seconds and points to
  `run_in_background`. Replayed over 400 sessions, it refused 105 of 2,490 different commands that
  mention `sleep`; the reviewer read the refusals and each was a real wait.
- **Status:** applied here, merged as `defbfc5`.
