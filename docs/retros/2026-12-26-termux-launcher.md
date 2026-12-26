# Retro: termux-launcher, 2026-12-26

Session `a7d1477e-cfcb-4fa3-b071-a20a7bdc7079`, project termux-launcher. The work it looks back on: the
app's first launch, built twice (films, five setup pages, guided practice), about 1,300 tool calls and
16 context resets. The user took up findings 1, 2 and 3. They are built and reviewed, and wait to be
merged after a pre-release (`fix/silent-test-runs` here, `feat/stale-words` in termux-launcher). Findings
4 to 7 were not picked and stay open.

## 1. A new page was built before anyone saw it (coding standards)

- **Evidence:** the first redesign was built on answers to four questions about the Dock and the order of
  the pages. The user had not seen what the pages said, and the message at review time had no picture. It
  was rejected, and about half its lines were gone the same day. The second version was built from an
  approved mock-up.
- **Change:** in termux-launcher's `docs/agents/ui-finish.md`, under "Before building": a new page, flow,
  illustration or film starts as a mock-up the developer has said yes to.
- **Limits:** the evidence is one session. It is not the "wait for a first look at the finished screen"
  the user turned down on 2026-12-25.
- **Status:** accepted, built.

## 2. A failed or empty test run could look green (automated checks)

- **Evidence:** the session reported passing tests for a build that had failed: the command went on after
  Gradle, so its own exit status was 0. Separately, Gradle fails a test task only when none of its
  `--tests` filters match. In nine days of session logs, 26 of 886 filtered runs had one that matched no
  test beside one that did.
- **Correction:** the retro first blamed two hidden failures on such a filter. That filter had matched a
  different test class, which this check does not catch.
- **Change:** `gradle-slot` fails a run with an unmatched filter (`bin/gradle-unmatched`) and leaves a note
  of each failed build, which `hooks/gradle-failures.sh` shows at the session's next prompt.
- **What the review added:** termux-launcher's `scripts/touched-tests.sh` gave every filter to the app's
  task, so a changed test of a library module never ran. JUnit 3 tests were not picked at all.
- **Status:** accepted, built.

## 3. Old wording stays behind after a text changes (automated checks)

- **Evidence:** "search the repo for the old name" was a rule kept by memory. After 79 texts changed, six
  lines of the user guide, six of the app's own texts and one agents' doc still had the old words.
- **Change:** `scripts/check-translations.py --since REF`, run by `contract-tests.sh`, lists places that
  still say a text's old words and translations that stayed. It never blocks.
- **What the review added:** the first version did not look in the app's own texts, and one text with a
  line break emptied the whole list in silence.
- **Status:** accepted, built.

## 4. The setup screens have no driver (information access)

- **Evidence:** setup was walked by hand 97 times, about an hour of emulator time. A squashed "1 of 6"
  turned up only that way.
- **Proposed change:** `setup PAGE`, `practice` and a language state in termux-launcher's
  `scripts/app-driver.sh`.
- **Status:** not picked by the user; open.

## 5. Two sessions edited the same files unseen (automated checks)

- **Evidence:** a branch that shared 38 files with this one merged while this one was being built, and
  ten files conflicted.
- **Proposed change:** a short script that lists which open worktrees change the same files.
- **Status:** not picked by the user; open.

## 6. Reading one very large class fills the context (tool economy)

- **Evidence:** `TermuxActivity.java` was about 17% of everything read. Also finding 5 of 2026-12-25.
- **Proposed change:** a small script that prints one method by name. Not tried.
- **Status:** not picked by the user; open.

## 7. `ad` leased another device than the one named (tool economy)

- **Evidence:** `ad lease acquire SLOT "…"` took the default emulator without a word; the slot is read only
  from `ad -s SLOT lease acquire`. The session also named the wrong build as the one on the phone, because
  another session had installed one since.
- **Proposed change:** refuse, or honour, a slot name given after `acquire`; print the installed build and
  its install time when a phone is leased.
- **Status:** not picked by the user; open.
