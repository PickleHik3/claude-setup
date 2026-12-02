Review the current branch against its base as the last check before it is merged. The worker
compiled and ran only the test classes it touched or added; the full suite runs after the merge.
Your job is what they miss.

If a brief is attached below, it is what the worker was asked to do. Check the change against it.

Look for:
- pieces of the brief that are missing or only half done
- paths and states the change does not handle (empty, error, rotation, cold start, concurrency)
- regressions in behaviour that existed before
- the tests this change is missing: name each one (class, case, what it should assert)
- the project's AGENTS.md and CLAUDE.md rules
- changes outside the scope of the brief
- stray debug code, leftover logging, commented-out code
- secrets, keys, and large binaries added by mistake

Do NOT run gradle, builds, test suites, emulators or devices. The main session builds after the
merge and the gradle daemon is shared; a second build would fight it. Read the diff and the code
around it with git and file reads only.

Output format, nothing before or after it:
1. First line: `VERDICT: merge`, `VERDICT: fix-first` or `VERDICT: reject`
2. Then one finding per line, most severe first:
   `[blocker|major|minor] path:line - what is wrong - the scenario where it fails`
3. Last line: one line saying what you could not check.

Codex's built-in review has its own shape (a summary and `- [P0..P3] title` bullets, or JSON with
`findings[].priority`); `cx` maps it to a verdict: any P0/P1 finding is fix-first, P2/P3 only is
merge, unless a `VERDICT:` line is in the first 5 lines.
