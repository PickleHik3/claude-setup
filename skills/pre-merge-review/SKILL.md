---
name: pre-merge-review
description: Review a working branch or worktree with the code-reviewer agent before merging it into the repo's main working branch (`git config claude.mainBranch`, e.g. v2-redesign in termux-launcher), then fix what holds up and merge. Use before merging any branch into the main working branch, and when the merge gate denies a merge for want of a review.
---

The repo's main working branch is the one its rules say work merges into (`git config
claude.mainBranch` names it). Before a branch lands there, it gets one review.

1. **Commit** everything on the branch. The review covers the head commit; a later commit needs a
   new review.
2. **Review.** Spawn the `code-reviewer` agent with:
   - the worktree path and the base (the main working branch);
   - what the change is for, in the user's words, and anything deliberately left for later, so it
     does not report that as a gap;
   - a report path: `<scratchpad>/reviews/<branch>.md`.

   It writes the report, stamps the head commit with its verdict and returns the P0 and P1
   findings. Run it in the background and carry on checking the change meanwhile.
3. **Fix.** Check each P0 and P1 finding against the code; fix the ones that hold. P2 and P3 are
   judgement calls: fix them when cheap, otherwise mention them to the user. After fixes, review
   again (step 2) as a **second round**: name the commit the first round stamped and its report,
   say which finding each new commit answers, and ask for `git diff <stamped>..HEAD` only. A
   second round costs about a third of a first, so a one-line follow-up gets one too, docs
   included: every round on release notes has found a false line. Once a second review raises
   only new edge cases, stop and give the user the findings: merging over a `fix-first` verdict
   is the user's decision.
4. **Merge** with the project's merge command (`scripts/merge-gated.sh <branch>` in
   termux-launcher, `git merge --no-ff <branch>` elsewhere), then tell the user what landed.
   `merge-gated.sh` pushes: first run `git log --oneline --first-parent origin/<main>..<main>`,
   and if anything there is not yours, pass `--no-push` unless the user said to push it. Propose
   an owed device check only when it is high value and high importance; it is written down only
   once the user says yes in chat.

A merge that needs no review (docs only, a revert):
`cx stamp <worktree> --kind skip --reason TEXT`. Stamp and merge in separate Bash calls: the gate
reads the whole command before any of it runs.

`hooks/review-gate.py` denies a merge into the main working branch whose head has no `merge`
stamp. Without `claude.mainBranch` set, it gates branches in `.claude/worktrees/` and
`worktree-agent-*` branches instead. Long-lived branches that merge in reviewed already (dev into
v2-redesign) are listed with `git config --add claude.noReviewBranch <name>`.
