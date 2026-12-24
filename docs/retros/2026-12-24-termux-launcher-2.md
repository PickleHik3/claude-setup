# Retro: termux-launcher, 2026-12-24 (2)

Session `89bf09dd-286f-49eb-b4c8-c54288ce8a4f`, project termux-launcher. The work it looks back on:
the review of every edit mode page (`feat/edit-review`, merged as `eb033ca690`) and four small fixes
after it (`fix/edit-small-things`, `1c88817a87`). All six findings were accepted by the user. The
termux-launcher side is merged as `e8c17f013d`.

## 1. The random undo test came last and stopped early (automated checks)

- **Evidence:** the first three reviews of edit mode each found a P1 in the same undo code. The
  seeded random test that finds such faults (`931db16020`) was written after the third, and it
  stopped comparing Home after the first Revert in a mix.
- **Change:** `WidgetAddReplaceUndoTest` holds every Undo against Home before that step, on past a
  Revert and a rebuilt window. `skills/pre-merge-review/SKILL.md`, step 1: undo gets a seeded random
  test before the review.
- **What it found at once:** three faults in Undo of a Revert, all older than the test change: two
  left an extra blank Home page, one lost a page the user had added. The review found two more by
  tracing orders the mixes had not reached: the first fault again by another way, and Undo of an app
  carried to a new page, which the mixes never did. Each is fixed with a named test, and the mixes
  carry apps too now.
- **Status:** applied, `4ca5d91b66` to `895d08132d` in termux-launcher, `c9baafe` here.

## 2. Release-note lines to strike were kept in a memory file (automated checks)

- **Evidence:** three `Notes:` lines were untrue by the end of the work (a Look that was removed, a
  claim a later commit corrected, a language no release had), and the command in
  `docs/agents/releasing.md` collects them all the same.
- **Change:** a `Notes-drop: <commit>` trailer, and `scripts/release-notes-lines.sh`, which leaves
  out what one names and fails on a trailer that names nothing.
- **Status:** applied, `dad3c503fc` in termux-launcher.

## 3. A missing expectation passed as a note (automated checks)

- **Evidence:** the sweep that presses every control in edit mode wrote "no expectation written" for
  77 of its 370 entries and passed. 51 came from one naming slip: the status bar opens the Home and
  Workspace cards.
- **Change:** a control with no expectation fails. The missing ones are written, and the Wallpaper
  card's own pages are checked too.
- **Status:** applied, `dc794191b8` in termux-launcher.

## 4. Full suites started beside a review (tool economy)

- **Evidence:** 11 of 20 full suite runs were stopped, 69 minutes in all, nine of them soon after a
  review that ran at the same time sent the branch back.
- **Change:** one suite, on the commit with the `merge` verdict. Finding 4 of the other retro of
  this day made the same change first; nothing more was needed.
- **Status:** already applied, `671127e`.

## 5. A fault was reported that no phone shows (automated checks)

- **Evidence:** a right-to-left run of the sweep showed rows the wrong way round, and a commit
  swapped them. `activity_termux.xml` pins the launcher shell left to right, so the swap was itself
  the bug. The second review caught it.
- **Change:** the sweep's screen is pinned the same way (`SweepBase`), and `AGENTS.md` lists the
  decision under "Already decided".
- **Status:** applied, `8529b805c2` in termux-launcher.

## 6. Reaching one page of edit mode by hand (tool economy)

- **Evidence:** 19 commands found and tapped a place on the edit strip by hand, to look at one page.
- **Change:** `scripts/app-driver.sh edit [CARD [PAGE]]`, with the smoke run on the same steps.
- **Status:** applied, `5faf3c7b4c` in termux-launcher.
