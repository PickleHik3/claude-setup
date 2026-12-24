# Retro: termux-launcher, 2026-12-24

Session `2c3d1df0-0bc6-40b3-8773-bb83c9701912`, project termux-launcher. The work it looks back on:
the CRT effect, the speed of the slide between Home and a Workspace, Full screen, and the Display
size bug. All seven findings were accepted and applied the same day: in termux-launcher on branch
`chore/retro-guards` (merged as `11526ab0b7`), here in merge `61f4bb0`.

## 1. The docs recorded a bug as a testing tip (navigation)

- **Evidence:** `docs/agents/testing.md:26` and `docs/agents/device-map.md:138` said to force-stop
  the app after a density or font change, "or the layout keeps the old dp scale". That was a bug
  users met when they changed Display size.
- **Change:** both tips deleted (the bug was fixed in `52e782d4dc`). The device map's quirks section
  now says a quirk of our own app is a bug to fix or file.
- **Status:** applied, `8741c83fe4`.

## 2. The Gradle guard denied the repo's own command (automated checks)

- **Evidence:** `scripts/touched-tests.sh` documents
  `gradle-slot :app:testDebugUnitTest $(scripts/touched-tests.sh <base>)`; `hooks/gradle-gate.py`
  denied it as a suite with no filter. The whole-suite rule fired 7 times in the session.
- **Change:** the guard takes that substitution as a filter, with cases in
  `hooks/test_gradle_gate.sh`. The script now prints a filter that matches nothing when it has no
  tests to name, so an empty answer cannot start the whole suite.
- **Status:** applied, `fa6e67c` here, `ec2d2a8607` and `82b8ecc296` in termux-launcher.

## 3. A reviewer's suggested fix caused the worst bug (coding standards)

- **Evidence:** the fix suggested for the icons emptied the app list, so pinned apps left the Dock
  after a Display size change. Review round 3 caught it.
- **Change:** `agents/code-reviewer.md`: trace a suggested fix like a finding, naming what else the
  call clears and who reads it.
- **Follow-up:** the same call sat in the app category code. Deleting a category made four of five
  pins vanish on an emulator. Fixed with a test.
- **Status:** applied, `58d277b` here, `c681f4a0be` in termux-launcher.

## 4. Full suites started before the review was done (tool economy)

- **Evidence:** five full suites started, four stopped because a review sent the branch back. Each
  takes 585 to 999 s and only one runs at a time. The suite stays: three runs failed on 22 December.
- **Change:** `skills/pre-merge-review/SKILL.md`: one suite, on the commit with the `merge` verdict.
- **Status:** applied, `671127e`.

## 5. The emulator was released before the verdict (tool economy)

- **Evidence:** the review came back with a finding to check on screen; another session had taken the
  emulator, and the next free one took about 20 minutes.
- **Change:** the same skill: keep the lease until the last round's verdict.
- **Status:** applied, `671127e`.

## 6. The timing script could not tell that a slide happened (automated checks)

- **Evidence:** `scripts/perf-frametime.sh` printed frame times for a swipe that moved nothing. A
  throwaway script did the check by hand all session.
- **Change:** a `lands` line in a scenario fails the run when the launcher is still at the same
  place. Four scenarios use it. Their coordinates were not re-measured on the phone, so a stale one
  will now fail.
- **Status:** applied, `bdb2842e38`.

## 7. Nothing stopped TermuxActivity.java from growing (automated checks)

- **Evidence:** 32,364 lines on 24 October, 47,129 on 10 December, 34,492 on 24 December. The rule
  that new behaviour goes in a module was only prose.
- **Change:** `TermuxActivityOnlyShrinksTest` in the contract tests: a limit of 34,750 lines that
  must come down as the file does.
- **Status:** applied, `1a3dfc8051`.
