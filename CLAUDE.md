# Working

Do the work in this session. Two subagents take the jobs that need a fresh pair of eyes:

| Agent | Use for |
|---|---|
| code-reviewer | Reviewing a branch before it merges into the repo's main working branch (the `pre-merge-review` skill). |
| device-checker | Checking a built change on an Android device the way its user meets it (the `android-control` skill). |

- Branch work happens in a worktree; a shared main checkout stays on its branch.
- Before merging a branch into the main working branch (v2-redesign in termux-launcher, dev in
  VN), follow the `pre-merge-review` skill. `hooks/review-gate.py` denies the merge until the
  head commit has a review.

# Seeing the work

- For a visual change, look at the result yourself before calling it done; a checker's "passed" is
  a claim. Before/after comparisons are for changes whose look is the point, not every tweak.
