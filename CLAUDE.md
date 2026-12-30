# Working

- Branch work happens in a worktree; a shared main checkout stays on its branch.
- Work on a branch meant to land is done when it is merged. Once it does what I asked and its checks
  pass, go straight on in the same turn: the `pre-merge-review` skill, its fixes, the merge, then the
  report. A question for me goes out while the review runs, and holds the merge only when it decides
  something I would see or lose and didn't ask for. These wait for my yes: a merge I asked to see or
  try first, or with a P0, P1 or failed check still open; a push the merge command doesn't make,
  unless I already allowed it for that repo; a release or store publish; an install on my phone; and
  whatever the merge command or the repo's own rules say to ask.
- A merge into a repo's main working branch (`git config claude.mainBranch`; v2-redesign in
  termux-launcher) needs a review of the head commit first, or a small stamp (`cx stamp --kind small`) on
  top of a reviewed commit: `hooks/review-gate.py` denies it otherwise. The `pre-merge-review` skill
  runs that review with the `code-reviewer` agent.
- Memory holds what the repo and git can't: no commit hashes, merge or push status, or owed
  checks. Delete a work entry once its work is merged, keeping only a decision not written down
  elsewhere. When I repeat what a note or rule already says, don't reword it: propose the script,
  default or removed step that makes it unnecessary.
- An owed device check is written down only when I say yes to it in chat. Propose one only when
  it is high value and high importance; the rest are recorded nowhere.
- An answer needs the same proof as a change. When the user says something is hard, slow, odd or
  broken, also as "how do I improve X", reproduce it on the running thing first; code, comments and
  docs only tell you where to look. Every cause, number and "yes" in a reply is one you observed (a
  run or a measurement; for a published fact, its page opened) or says "not checked" in its own
  sentence, and advice rests only on observed ones.
- For a visual change, look at the result yourself before calling it done.
- For a web page, use `agent-browser` (its skill); the user watches or signs in on the dashboard
  link `ab-dashboard` prints.
- To move a file between devices (amal-build, macmini, office-win, the phone's Termux), use `xfer`
  (`xfer put`, `xfer get KEY`, `xfer ls`; `xfer url KEY` for a curl link): it goes through
  Cloudflare R2 at each device's own speed. Not git or GitHub, and not scp or Taildrop over
  Tailscale, which relays these devices. `get` deletes the file from R2 once it is here; add
  `--keep` only when another device still needs it.
- A question for the user that a picture makes clearer (a layout, a diagram, options side by
  side) gets one: draw a PNG in the scratchpad and Read it just before the AskUserQuestion call.
  It draws in the terminal and stays in view while the dialog is open.
- Grilling (`grilling`, `/grill-me`, `/grill-with-docs`) asks each round through AskUserQuestion:
  your recommended answer is the first option, marked "(Recommended)", and a frontier of more than
  four questions goes out as consecutive calls in the same round.
