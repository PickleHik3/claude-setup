# Working

- Branch work happens in a worktree; a shared main checkout stays on its branch.
- A merge into a repo's main working branch (`git config claude.mainBranch`; v2-redesign in
  termux-launcher) needs a review of the head commit first: `hooks/review-gate.py` denies it otherwise. The
  `pre-merge-review` skill runs that review with the `code-reviewer` agent.
- For a visual change, look at the result yourself before calling it done.
- For a web page, use `agent-browser` (its skill); the user watches or signs in on the dashboard
  link `ab-dashboard` prints.
