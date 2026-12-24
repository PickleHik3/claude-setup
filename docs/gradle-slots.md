# Gradle slots: how builds share amal-build

`bin/gradle-slot` limits how many Gradle builds run at once (6 slots on amal-build). This page keeps
why it works as it does, what was measured, and what changed when.

## The job log

`~/.local/state/gradle-slots/jobs.tsv`, one line per job, written when it ends. `gradle-slot-report
[--days N]` summarises it.

| Column | Meaning |
|---|---|
| `start` | when the job asked for a slot (epoch seconds) |
| `label` | the worktree, or `--label` |
| `work` | task names and the number of `--tests` filters, or `run:<command>`. Option values are left out: a `-P` can hold a secret |
| `slots`, `of` | slots it took, slots there were |
| `others` | other slots held at the moment it started |
| `workers` | the `--max-workers` that gradle-slot added, `-` for none; for a `--run` job, the cap on the builds inside it |
| `waited_s`, `held_s` | time in the queue, time holding the slots |
| `cpu_busy_pct` | how busy the whole machine was while the job ran |
| `mem_free_gb` | memory available when it started |
| `result` | Gradle's exit status, or `queued` when it left the queue before it ran |

Not in it: a job killed with SIGKILL, builds nested inside a `--run` job, and the time a suite waits on the lock of
termux-launcher's own `scripts/full-suite.sh`, which comes before gradle-slot.

## Why a worker cap, and only beside other builds

A slot counts builds, not CPU. termux-launcher allows 12 workers a build and 6 test forks, so six
slots could ask for 72 workers on 32 vCPUs. With the cap a build gets 4 workers per slot it holds, so
six slots come to 24 and leave room for the emulators. A suite takes two slots, so its 8 workers still allow its 6
forks. Gradle lowers a test task's forks to `--max-workers` by itself, and the option does not
start a second daemon.

A build that starts alone keeps its 12: most builds do run alone (see the baseline). The cap is decided once, at the
start: a build that began alone keeps 12 when others join.

Considered and left out until the log shows a need:

- CPU tokens in place of slots, and separate lanes for quick and heavy jobs. `--tests` does not mean
  quick: some runs pass dozens of patterns and use all their forks.
- `nice`. It reaches the Gradle client and not a running daemon, which does the work. Gradle's
  `--priority low` does reach it, but needs daemons of its own, 6 GB of heap each.

## Before the change (17 to 22 December 2026)

From session transcripts, foreground build calls only; background builds were not counted.

- Time a call spent outside Gradle's own build time: median 1 to 3 s a day. On 22 December 38 of 150
  calls spent over 30 s and 10 over 2 minutes. That includes other work in the same command, so it is
  an upper limit on the wait.
- Of 677 minutes with a foreground build running, 614 had only one.
- CPU (`sar`, 10-minute samples): 34% busy on average on 22 December up to 15:20, 78% at most; 4 to
  18% on the days from 14 to 21 December that have data.
- All six slots held, 22 December 15:32: load 54. Two minutes later, still all held and one job
  queued: 38% of the CPU idle, 47 of 62 GB of memory in use.

## Older versions come from the store

`bin/apk-store` keeps every debug or staging APK that a build through `gradle-slot` makes from a clean commit
(x86_64 and arm64-v8a). termux-launcher's merge gate builds each merge, so each merge's debug APK is there.

Why: from 22 to 24 December 2026 sessions checked out an older commit and built it to compare with, 11 times
for a debug APK that the merge gate had already built and the next merge had overwritten (15 minutes of
builds). Others kept 161 APKs, 15.7 GB, in their own scratchpads, where no other session looks.

Not stored: a build with uncommitted changes, with `-P` options or variables that change what is inside, and
one nested in a `--run` job. A release build is unsigned; sign it, then `apk-store put`.

## To decide from the first week of the log

- Do jobs wait for a slot while the CPU has room? Then raise `~/.config/gradle-slots/slots`.
- Is the CPU at its limit with the slots full? Then lower `~/.config/gradle-slots/workers`.
- Do capped builds hold their slots much longer than builds that ran alone? Then the cap costs more
  than it saves; raise it, or set it to 0.
- Do small jobs wait behind suites? Only then are lanes worth building.

## Change log

- 2026-12-24: `apk-store`, filled by `gradle-slot`.
- 2026-12-22: worker cap for builds that start beside others; job log and `gradle-slot-report`;
  `gradle-orphans`, run by `/wrap-up`, after six test workers of a deleted worktree were found idle
  13 hours after their daemon had gone.
