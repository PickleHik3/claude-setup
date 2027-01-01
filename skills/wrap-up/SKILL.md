---
name: wrap-up
description: Close out a session before the user ends it - land or park this session's branches, leave a handoff for each unfinished thread so a later session can pick it up, file small leftovers in the repo's leftovers issue, record retro findings in claude-setup, remove worktrees and update memory. The user starts it by typing /wrap-up; if they ask in other words, tell them to type it.
disable-model-invocation: true
---

Close out this session's own work so the next session can carry on without this conversation.
Touch nothing another session owns.

1. **Branches and worktrees this session created or used.** For each one:
   - merged: remove the worktree and delete the branch with `git branch -d`;
   - finished but not merged: run the `pre-merge-review` skill on it now, through the merge. One that
     waits for the user's yes (CLAUDE.md lists which): say so and ask;
   - unfinished: commit it as WIP on its branch (never on a shared branch), keep it, and note it.

   Uncommitted edits this session made directly in a shared checkout (not a worktree): list them
   and ask whether to commit them there or move them to a WIP branch in a worktree.
2. **Background work.** Stop any background command, log capture, monitor loop or emulator this
   session started. Release anything it leased or locked, and leave what another session started.
   Then, where it is installed, run `gradle-orphans --kill`: it stops Gradle test workers whose
   daemon is gone. No session can own one of those, so this is safe while others build.
3. **Unpushed commits.** List them per branch; push only if the user says so.
4. **Handoffs.** For each thread still open (a WIP branch, an unmerged branch, an investigation
   with no branch yet), write `handoff-<slug>.md` in this project's memory folder
   (the one your memory instructions name), as a `project` memory. The reader is a later session
   with none of this conversation and no one to ask, so write it out in full:
   - the goal, in the user's words;
   - where it stands: branch and hash, what is done, what is verified and how;
   - the next steps, in order, with the commands that check them;
   - decisions already made and why, so they are not reopened;
   - claims the next session should check against the code before trusting.

   Skip the handoff when the branch's commits and the In flight line already tell the next
   session everything above.

   A device check still owed is not an open thread. One that went along with its merge (`--check`) is on
   the list already. If any other is high value and high importance,
   propose it to the user in chat; it goes on the project's list only once they say yes.
   Otherwise it is recorded nowhere: not in a handoff, a memory or an In flight line.
5. **Leftovers.** Small things this session found and did not do go into the repo's leftovers issue,
   without asking. `git config claude.leftoversIssue` names it. Where it is not set, or `leftovers` is not
   installed, list them in the report instead; for an unset one, ask which issue to use or whether to
   open one.
   - **Collect** from the conversation, what you told the user was left included, and from every
     report of each merged branch in `leftovers reviews`, all rounds in a file included: a later round
     does not repeat what an earlier one left. That also covers what a compaction dropped. Keep what
     still holds in the merged code.
   - **Elsewhere:** what a handoff carries stays there; an owed device check follows step 4; what the
     user chose to keep as it is is no leftover. A security hole goes to the user in chat only, since
     the issue can be public.
   - **Compare** with `leftovers show`: the same thing in other words is already listed, and an item
     whose fix this session merged comes off with `--done`.
   - **Sort** by who meets it, as a report's findings are tagged: `normal` in normal use; `rare` only after a rare order of steps, setting
     or failure; `code` nobody, such as a missing test, dead code or a comment's wording. In doubt
     between the first two, `rare`.
   - **Write** each for a reader without this conversation: what goes wrong, in bold and as the user
     sees it; when; then the class or method, and whether it was seen or only read in the code. Reuse an
     area heading the issue has.
   - **File** everything in one `leftovers update` (`leftovers --help` has the format).

   Done when each thing collected is filed, already listed, or in one of the places under Elsewhere.
6. **Memory.** Keep the project's "In flight" lines in `MEMORY.md` current: one line per open
   thread with its branch and a link to its handoff file, if it has one. When work lands, delete its
   line and its handoff file, even when a device check is still owed. Save durable facts and
   decisions; never a status log of what was done.
7. **Retro.** If `/retro` (`mattpocock-skills:retro`) ran in this session, record its findings in
   `~/Projects/claude-setup/docs/retros/<YYYY-MM-DD>-<project>.md` (add `-2`, `-3` if it exists).
   This repo holds the hooks, skills and instructions the findings are about, so a session working
   on it can act on them later. Write the session id and project, then each finding in retro's
   order: its category, the evidence (`path:line`, a command, the moment in the session), the
   proposed change and where it would go, and whether the user accepted, rejected or already
   applied it here. Commit that file alone, on whatever branch the checkout is on, leaving
   everything else in the checkout as it is:
   `git -C ~/Projects/claude-setup add <file> && git -C ~/Projects/claude-setup commit -m "retro: <project> <date>" -- <file>`.
   Never push. If the checkout is mid-merge or mid-rebase, write the file, don't commit, and say so.
8. **Report** in five lines or fewer: what landed, what is parked and where (with its handoff),
   what is unpushed, the leftovers filed (the `normal` ones by name, the others as a count, the issue's
   link), and the retro file with its commit. A part with nothing in it gets no line.

`agent-tidy` (timer off by default) later removes merged, clean worktrees idle for a day, and APKs and
traces in the scratch folders two days after their last use. Everything else you leave stays.
