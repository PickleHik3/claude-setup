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
| `waited_s`, `held_s` | time in the queue, a wait for the checkout's other build included; time holding the slots |
| `cpu_busy_pct` | how busy the whole machine was while the job ran |
| `mem_free_gb` | memory available when it started |
| `result` | Gradle's exit status, or `queued` when it left the queue before it ran |

Not in it: a job killed with SIGKILL, builds nested inside a `--run` job, and the time a suite waits on the lock of
termux-launcher's own `scripts/full-suite.sh`, which comes before gradle-slot.

## A test run that only looks passed

- **A filter that matches nothing.** Gradle fails a test task when none of its `--tests` filters match, and
  says nothing when one of several does not. Of 886 filtered runs in the session logs of the nine days to 26 December 2026, 26 had such a
  filter beside one that matched. `bin/gradle-unmatched` compares the filters with the result files after a run
  that passed, and the run then fails with exit 1. A filter that matches the wrong test still passes.
- **A failure behind another command.** `gradle-slot … ; something` and `gradle-slot … | tail` end with the exit status
  of what came last, and that is what a background command reports. So a failed build leaves a line in
  `failed/<session>` beside the job log, and `hooks/gradle-failures.sh` shows it once, at the session's next prompt (the
  one that says a background command ended included). Builds stopped on purpose (130, 143) are left out.
- **A review that starts too early.** On 27 December 2026 a branch went to review while its tests ran: the one
  serious finding was four tests that run was about to fail, and it took a second round. `bin/gradle-red`
  keeps the classes that failed in `gradle-slot.red` in the checkout's git directory, each until it has passed itself,
  and `hooks/review-order-gate.py` denies the review while there is one, or while a test run goes on.

## Why each slot has its own daemon

Gradle keeps the daemons it can reuse in one registry, and stops one 10 seconds after its build when another
that fits was used since. With one registry for all slots, 523 of 2,807 builds from 22 to 25 December 2026 started
a cold daemon, at a median of 40 s more than a warm one for the same worktree and tasks. So a build that
holds slot N uses the registry in `~/.cache/gradle-slots/daemon-N`. The first free slot is taken first, so a
quiet machine still keeps one warm daemon.

- An idle daemon goes after 10 minutes. Gradle's own rule that stops idle ones when memory runs low spares the
  last one of a registry, so it does not help here; 10 minutes left at least 3.2 GB free when replayed.
- Logs are in `~/.cache/gradle-slots/daemon-N/9.2.1/`. A plain `./gradlew --status` does not list these
  daemons, and a plain `--stop` does not reach them.
- `GRADLE_SLOT_DAEMONS=0` goes back to the shared registry.

## Why one build at a time in a checkout

Two builds in one worktree write the same `build/` folder. Of 43 that overlapped in those three days, 9 failed
on damaged files, which read like errors in the code. The second now waits, before it queues for a slot, and
says for which build. Builds inside a `--run` job take no lock, and the lock goes with gradle-slot itself: after a
`kill -9` of it alone, the next build does not wait for the gradlew that lives on.

## Why a worker cap, and only beside other builds

A slot counts builds, not CPU. termux-launcher allows 12 workers a build and 6 test forks, so six
slots could ask for 72 workers on 32 vCPUs. With the cap a build gets 4 workers per slot it holds, so
six slots come to 24 and leave room for the emulators. A suite takes two slots, so its 8 workers still allow its 6
forks. Gradle lowers a test task's forks to `--max-workers` by itself, and the option does not
start a second daemon.

A build that starts alone keeps its 12: most builds do run alone (see the baseline). The cap is decided once, at the
start: a build that began alone keeps 12 when others join.

## Why a build waits for memory

Slots and workers limit the CPU; nothing limited memory. On 28 December 2026 amal-build (62 GB, 2 GB of swap,
full) ran out: at 21:45 the kernel killed an emulator. In memory then: Java 35.6 GB, about 6 GB a
slot; two emulators 13.7 GB; shared memory, mostly the emulators' disks in `/tmp`, 6.9 GB. Four minutes before, three
builds had started with 6 GB available. At 21:00, with 0.8 GB available, half the CPU time was a wait for
the disk, because programs' own pages were being read back.

So a build that would start beside others waits while less than 10 GB is available
(`~/.config/gradle-slots/mem-gb`). It waits with its slot in hand and the queue behind it, and goes ahead when it is
the only build left. Of 5,603 jobs in the seven days to then, 78 had started below 10 GB, 41 of them that
day. The check is made once, at the start: builds that start together all see the same free memory.

In the log this wait is part of `waited_s`. `mem_free_gb` is read after it.

## Left out so far

Until the log shows a need:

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

## Why a whole unit suite needs a word

A unit-test task with no `--tests` exits 2 unless it comes from a script that says so (a label that starts with
`full-suite`, or `FULL_SUITE=1`). The gradle-gate hook used to refuse it from the command's text, where a filter in
a variable counts as none: of 76 refusals from 14 to 24 December, 67 had a filter. gradle-slot sees the
arguments Gradle gets.

## Decided from the first week of the log (22 to 28 December 2026)

- Do jobs wait for a slot while the CPU has room? Yes, on the 28th: 3.8 hours of waiting in all, against
  under one on each other day, with the CPU 68% busy on average while all six slots were held. Still
  six slots, because memory was the limit. With 96 GB in the VM, eight may fit: look at the log again after
  a few days of that.
- Is the CPU at its limit with the slots full? No. The workers stay at 4.
- Do capped builds hold their slots much longer than builds that ran alone? Not up to 25 December: among 1,818
  jobs that met other builds either way, capped ones took 0.9 times as long. The cap stays at 4.
- Do small jobs wait behind suites? Of 66 waits over 2 minutes, 39 overlapped a full suite. No lanes yet: more
  slots would shorten the same waits.

## Change log

- 2026-12-29: termux-launcher's full suite runs in CI after a merge, not here on each branch
  (`docs/review-rounds.md`).
- 2026-12-28: a build beside others waits while less than 10 GB of memory is available; emu2's disks moved out of
  `/tmp`; `agent-tidy` empties Gradle's temp folder of files a day old (158,000 files, 5.2 GB).
- 2026-12-25: a daemon for each slot, one build at a time in a checkout, and the refusal of a whole unit suite
  moved here from the hook.
- 2026-12-24: `apk-store`, filled by `gradle-slot`.
- 2026-12-22: worker cap for builds that start beside others; job log and `gradle-slot-report`;
  `gradle-orphans`, run by `/wrap-up`, after six test workers of a deleted worktree were found idle
  13 hours after their daemon had gone.
