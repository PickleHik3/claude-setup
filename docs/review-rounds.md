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

- P2 and P3 are fixed when someone meets them in normal use; the rest are listed for the user.
- `cx stamp --kind small` replaces the round for a small change after a `merge` verdict. It counts from the
  branch's last review, so small changes add up. It refuses over 30 lines of code (`SMALL_LINES` in
  `bin/cx`; skills and agent files count as code), a binary file, a merged branch, a rebased or amended
  one, and one whose last review said `fix-first`.

## To look at again

If a bug reaches the main branch through a small stamp, lower `SMALL_LINES`. The stamps name the commit each
one stands on: `grep -l '"kind": "small"' ~/.local/state/cx/stamps/*`.

Reports are kept in `~/.local/state/cx/reports/<commit>.md` since 25 December. One file can hold several
rounds: count only what stands after its last `VERDICT:` line.
