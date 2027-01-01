---
name: pre-merge-review
description: Review a working branch or worktree with the code-reviewer agent before merging it into the repo's main working branch (`git config claude.mainBranch`, e.g. v2-redesign in termux-launcher), then fix what holds up and merge. Use as soon as the work on a branch does what was asked and its checks pass, without asking first, and when the merge gate denies a merge for want of a review.
---

The repo's main working branch is the one its rules say work merges into (`git config
claude.mainBranch` names it). Before a branch lands there, it gets one review.

1. **Check what the user would see.** Finish this sentence: "On <screen>, the user now sees ___ instead
   of ___." For a bug fix, the second blank is the fault. The sentence decides the look, and the look
   covers what it names and nothing else:
   - **Nothing to fill in** (a refactoring, scripts, docs, logic that a test covers): no device and no
     pictures. Tests and the review are enough.
   - **One still card or page looks different** (size, colour, text, light or dark): a picture drawn by a
     test, without an emulator, in light and dark and at 1.3 times the text size. In termux-launcher
     `AssistantCardRenderTest` shows how, run with `-Preports.renders`. Where the project has no such
     tests, one look on an emulator.
   - **Something moves, or depends on the keyboard, turning the phone, several windows, the wallpaper or
     going back and forth:** one look on the emulator, along that path only.
   - **Smoothness, or glass while it moves:** a real device (the HTC). An emulator can't show it.
   - **It could lose data or settings, or stop the app from starting:** a full check on the emulator before
     the merge, even when nothing looks different: an update over the version before, a restart, cancel,
     Back and Undo. Only this one waits for a device with `--must`; when that gives up, don't merge, and tell
     the user the check is open.

   Go through the pictures with the project's UI rules, or else the checklist in the `android-control`
   skill's `references/visual-review.md`; fix what is uneven, misaligned or tacked on, and keep the final ones.

   **No device free:** `ad ... lease acquire --wait` gives up after about 5 minutes. Then, but never for the last kind above, write the look down
   as a pending check, what to do and what is seen when it is right, and go on with the review and the
   merge. In termux-launcher it goes along on the merge as `--check "DEVICE IMPORTANCE: what to do: what is seen
   when it is right"`, for the device that can show it, and one session goes through each device's checks in one pass,
   the critical ones first. `scripts/device-checks.sh` there lists them; its top says which words to use. Elsewhere name it in the
   report to the user.

   Before every review, whatever the sentence says:
   - **Siblings.** For each bug fixed, search for the same mistake in the code beside it, and fix
     it there too.
   - **Checks.** The tests the change touches and the project's contract checks
     (`scripts/contract-tests.sh` in termux-launcher; with `--build` when the branch changes native code or
     Gradle files).
   - **Order.** Undo, and any state that depends on the order of steps, gets a seeded random test:
     mixes of every step, each Undo held against what stood before that step.
2. **Commit** everything on the branch. The review covers the head commit; step 4 says what a later
   commit needs.
3. **Review.** Spawn the `code-reviewer` agent with:
   - the worktree path and the base (the main working branch);
   - what the change is for, in the user's words, and anything deliberately left for later, so it
     does not report that as a gap;
   - for a bug fix, what was seen that showed the cause and the same look after the fix, or "from
     reading only";
   - the sentence of step 1, or "nothing looks different";
   - for a change that shows on screen, the paths of the final pictures. If the user approved a
     picture or mock-up of it, add one picture with that beside the build, and list the differences
     you kept;
   - the checks left pending because no device was free;
   - a report path: `<scratchpad>/reviews/<branch>.md`.

   It writes the report, stamps the head commit with its verdict and returns the P0 and P1
   findings. Run it in the background.
4. **Fix.** Read the whole report and check each finding against the code, then make every fix in one
   batch:
   - **P0 and P1** that hold: fix them all.
   - **P2 and P3** that hold: fix those tagged `normal`. Leave `rare` and `code` ones in the report,
     where `/wrap-up` finds them for the leftovers issue. They don't hold the merge up.

   Test the batch with the tests it touches, then run the project's contract checks once more on it. In
   termux-launcher that run is what lets `scripts/merge-gated.sh` push the branch at once; a batch that
   changes a settings declaration needs it with `--regenerate`.

   What the batch needs next depends on the last verdict:
   - **After `merge`:** `cx stamp <worktree> --kind small --reason TEXT`. It takes docs, tests and
     a few lines of code on top of the reviewed commit. When it refuses, the batch gets a second round.
   - **After `fix-first`:** a **second round**. Review again (step 3): name the commit the last round
     stamped and its report (`~/.local/state/cx/reports/<commit>.md`), say which finding each new commit answers, and ask for
     `git diff <stamped>..HEAD` only.

   Done when the head commit has a `merge` or a small stamp. Merging over a `fix-first` verdict is the
   user's decision.
5. **Whole suite.** Where CI runs it on the main working branch, leave it to CI: in termux-launcher the
   merge command starts it, at most every four hours, and a later merge prints the result. Run it here
   only for a removal or refactor too large to merge without it (`EARLY=1 scripts/full-suite.sh`), or,
   in a repo without such a CI run, for a change the touched tests cannot cover: once, on the stamped
   head that will be merged.
6. **Merge**, in the same turn as the clean verdict, with the project's merge command
   (`scripts/merge-gated.sh <branch>` in termux-launcher, which also pushes; `git merge --no-ff <branch>`
   elsewhere). CLAUDE.md lists the few merges that wait for the user. Then tell the user what landed: of the
   findings left, name the `normal` ones and give a count of the others.
   A check left pending goes along here as `--check` in termux-launcher, and in that report elsewhere. Ask
   once more for a device before the merge, without `--wait`; a check that passed is not pending.

   `merge-gated.sh` pushes in seconds a branch whose head passed `scripts/contract-tests.sh`. Its last
   lines then name a `scripts/merge-check.sh` command, which builds and tests the merged result: start
   that in the background and report to the user at once, without waiting for it or for GitHub's tests.
   When it says this merge broke something, repair that straight away, on a new branch. A branch without a
   passed run is checked before the push, which takes minutes: run that in the background. Never work in
   `wt-merge-check`, and don't watch or work around another session's merge.
   - **What it pushes.** Earlier merges still waiting there go out too: each passed its own checks.
     Pass `--no-push` only when the user asked to hold this merge; later merges are then held with it.
   - **CI is RED** in its output: tell the user, with the failing step and the run's link, and fix it when
     the run holds a commit of yours. Nobody else is told.
   - **A failed check or a conflict** leaves the main working branch as it was. Merge the branch the
     output names into yours in your worktree, fix or resolve it there, review the new commits, run
     it again. For the merge commit, ask the second round for `git show --remerge-diff <merge>`,
     which shows only what was resolved by hand.

A merge that needs no review (docs only, a revert):
`cx stamp <worktree> --kind skip --reason TEXT`. Stamp and merge in separate Bash calls: the gate
reads the whole command before any of it runs.

`hooks/review-gate.py` denies a merge into the main working branch whose head has no `merge`, small
or skip stamp. Why the rounds are kept few: `docs/review-rounds.md` in claude-setup. Without `claude.mainBranch` set, it gates branches in `.claude/worktrees/` and
`worktree-agent-*` branches instead. Long-lived branches that merge in reviewed already (dev into
v2-redesign) are listed with `git config --add claude.noReviewBranch <name>`.
