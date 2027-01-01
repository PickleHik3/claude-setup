# Review rounds: why they are kept few

`skills/pre-merge-review` gives a branch one review, and more only where they find something. This page
keeps the numbers behind that.

## What was measured (24 December 2026)

From the stamps `cx` keeps for termux-launcher, 12 to 24 December. Rounds count every review of a branch.

| | 12 to 21 Dec | 22 to 24 Dec |
|---|---|---|
| Branches, rounds | 331, 697 | 145, 417 |
| Rounds per branch | 2.1 | 2.9 |
| First reviews that sent the branch back | 33% | 43% |

- 185 of the 417 rounds came after a `merge` verdict. 12 of them sent the branch back.
- Of those 185, 72 were docs, tests or up to 30 lines of code, with no branch merged in. Two were sent back:
  a wallpaper fix of 9 lines that did not fix it, and 12 lines in the terminal's line wrapping.
- The larger ones and those that merged the main branch in caught a crash on a resize and pins lost from the
  Dock, so they still get a round.
- Of 26 P2 and P3 findings drawn at random, 8 showed in normal use. The rest were rare orders of steps or
  settings (10), and tests, docs and leftovers (8).

Two things had raised the count: the skill asked for a fix of every finding a user could reach, whatever its
rating, and for a new round after every fix, one line included (22 December). Reviews also found more: 4.5
findings in a first report against 3.7. Which of the two weighs more was not separated.

## What holds since

- P2 and P3 are fixed when someone meets them in normal use; the rest stay in the report for `/wrap-up`.
- `cx stamp --kind small` replaces the round for a small change after a `merge` verdict. It counts from the
  branch's last review, so small changes add up. It refuses over 50 lines of code (`SMALL_LINES` in
  `bin/cx`; skills and agent files count as code), a binary file, a merged branch, a rebased or amended
  one, and one whose last review said `fix-first`.

## What was measured again (30 December 2026)

termux-launcher, 25 to 30 December: 189 repeat rounds whose commits are still here.

- 76 came after a `merge` verdict. In 52 of those the branch held only new commits, nothing merged in or
  rebased. The 30 with up to 50 lines of code found no P0 or P1. The three that did had 61, 63 and 70 lines.
  So `SMALL_LINES` went from 30 to 50.
- 113 came after `fix-first`; 22 were sent back again, 7 of them for fixes of up to 60 lines. That round stays.
- In all repos, about 45% of first reviews had a P0 or P1, and about three in four of those had exactly one. The reviewer's rules did not say
  what makes a P1. Of 30 P1 drawn at random, about 8 needed an unusual setting or order of steps. Of 94 P2
  and P3, about 17% showed in normal use, 44% were rare and 39% were tests, docs or wording. (One reader's
  sorting.)

So since 30 December each finding is tagged `normal`, `rare` or `code`, and a rare one is a P1 only when it
does lasting harm. Large text is checked at 1.3 times; sessions had picked anything from 1.15 to 2.

## What a review costs in builds (25 to 29 December 2026)

From `gradle-slot`'s job log and the stamps: 2,936 jobs on amal-build, 95 slot-hours (a job's time by the
slots it holds). The reviewer runs no builds; the steps around it take 59%.

| | Share |
|---|---|
| Full suites on branches | 23% |
| Between a branch's first and last stamp: fixes and their tests | 23% |
| The merge check | 8% |
| Contract tests before the first review | 6% |

- 70 full suites ran on 51 worktrees: 54 passed, 10 were stopped, 6 failed (5 worktrees). One was running in 59%
  of the time that four or more slots were busy. So since 29 December CI runs the suite on what was merged,
  started by `merge-gated.sh`, and a branch runs it only for a large removal or refactor.
- Contract tests took 3.2 slot-hours between stamps, and the merge check repeats them on the merged result;
  4 of its 172 jobs failed. So they ran before the first review and not after its fixes, where the merge command
  ran them. Since 1 January 2027 they run after the fixes again, and the merge no longer waits: the user chose to
  push a branch that passed them at once and to check the merged result after that. The merge check had a median
  of 139 s over three days, and stopped 12 of 194 merges, nearly all for a source rule and not for broken code.

## Which changes get a look (1 January 2027)

Until then every change was tried on the running app: turned, light and dark, large text and more. In the night to
1 January, devices took 22 of 97 session-hours, waiting for one included; builds and tests took about 7. Nine refactoring branches in
six days were all tried on a device, with almost 400 commands; a keyword search of what the sessions wrote
found no fault that the refactoring had caused. One pass over everything merged that night found five faults in the app.
So the user chose: the look follows from what the user would see differently, and the combined pass stays.
What a change touches by accident shows up in that pass, after the merge.

61 waits for a device in four days took 11 hours; 37 lasted over 5 minutes, 14 over 20. So `ad ... --wait` gives up after 5
minutes, or 10 for a lease that ends by then, and the check goes along with the merge as pending.

## To look at again

If CI on v2-redesign is red more often than before 29 December, or a red one stays for more than a day, the suite
has to go back before the merge for more changes than large refactors.

If the combined pass finds faults that one look at the single change would have shown, more changes need that look.

If a bug reaches the main branch through a small stamp, lower `SMALL_LINES`. The stamps name the commit each
one stands on: `grep -l '"kind": "small"' ~/.local/state/cx/stamps/*`.

Reports are kept in `~/.local/state/cx/reports/<commit>.md` since 25 December. One file can hold several
rounds: count only what stands after its last `VERDICT:` line.
