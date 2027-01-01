# claude-setup

A Claude Code setup that keeps the main session close to Claude Code's defaults: it does the
work itself, and two subagents take the jobs that want a fresh pair of eyes. `code-reviewer`
(Opus) reviews a branch before it merges into the repo's main working branch, and
`device-checker` (Sonnet, in the Android module) checks a build on a device from the screen alone.
Hooks guard merges, Gradle and a few shell traps. Everything installs into one `~/.claude`, with
no sudo; the one third-party piece is the mattpocock-skills plugin. An optional Android module
adds device driving for apps.

## What's here

| Path | What it is |
|---|---|
| `CLAUDE.md` | Global instructions: the two subagents, worktrees, review before merge |
| `agents/code-reviewer.md` | Read-only reviewer on Opus, high effort: reviews a branch against its base, writes a report with a verdict and stamps it with `cx stamp` |
| `agents/Explore.md` | Override of the built-in Explore agent on Haiku, medium effort; with `CLAUDE_CODE_SUBAGENT_MODEL=sonnet` (set by the installer) general-purpose and other built-ins without a model of their own run on Sonnet, while Plan keeps the main model. Both choices come from the model-performance ledger. Profiles that set `ANTHROPIC_BASE_URL` get neither |
| `skills/pre-merge-review/` | Before a branch merges into the main working branch: review with `code-reviewer`, fix what holds up, merge |
| `skills/improve-architecture/` | `/improve-architecture [area]`: runs the plugin's `improve-codebase-architecture` review, then carries out the whole list by the user's standing answer, asking only before a change to the app's UI or behaviour |
| `output-styles/plain.md` | How Claude writes to the user: whole sentences that start from the situation, no invented names. The installer selects it with `outputStyle` unless the profile already has one; `/output-style default` turns it off in a project |
| `hooks/pkill-gate.py` | PreToolUse hook on `Bash`: denies `pkill -f PATTERN` and `pgrep -f PATTERN`, which match the shell running them (pkill kills it, pgrep always finds it); a bracket in the pattern (`'[l]ogcat'`) or a saved PID is the way round |
| `hooks/wait-loop-gate.py` | PreToolUse hook on `Bash`: denies an `until`/`while` polling loop on `pgrep` or on `grep -q` with `sleep`, which never ends or outlives its job (use `run_in_background` or `timeout: 600000`), and a foreground `sleep` over a minute, which blocks the session (use `run_in_background`) |
| `hooks/gradle-gate.py` | PreToolUse hook on `Bash`: denies a bare `./gradlew ...` (use `gradle-slot`), and any `--stop`, which would kill other sessions' daemons; `--version`/`--help` and `gradle-slot` itself pass |
| `hooks/gradle-failures.sh` | UserPromptSubmit hook: names the session's Gradle builds that failed since its last prompt, each once, also when the command that ran them ended well |
| `hooks/review-gate.py` | PreToolUse hook on `Bash`: denies a merge into the repo's main working branch (`git config claude.mainBranch`; long-lived branches exempt with `claude.noReviewBranch`) until its head commit has a `merge`, small or skip stamp; in a repo with no main branch set, it gates `worktree-agent-*` and `.claude/worktrees/` branches |
| `hooks/review-order-gate.py` | PreToolUse hook on `Agent`: denies a `code-reviewer` start while tests are running in the worktree its brief names, or while a test class is red there. A class the brief names passes |
| `hooks/device-lease-gate.py` | PreToolUse hook on `Bash` (Android module): denies a raw `adb -s SERIAL ...`, reads included, while another session holds the `ad` lease on that device, the user banned that emulator (`ad -s NAME ban`), or while its user has the phone back (`ad -s NAME word busy`); `ad` writes the `serial=` lines it compares. Any other device nobody has leased is not gated |
| `bin/gradle-slot` | Caps concurrent Gradle builds across all sessions and worktrees (3 slots by default; `$GRADLE_SLOTS`, `~/.config/gradle-slots/slots`): `gradle-slot <args>` runs the nearest `gradlew` once a slot is free, `--run -- CMD` runs a suite script in one, `--slots K` takes several, `--status` shows who holds them; flock-based, so a crash frees the slot, and daemons are never touched. Each slot keeps its own warm Gradle daemon, and a checkout builds one thing at a time. A unit-test task with no `--tests` filter is refused (a whole suite holds a slot for minutes; `FULL_SUITE=1` or a repo's suite script runs one on purpose), and a run that passed fails when one of its filters matched no test (`bin/gradle-unmatched`). The test classes that are red in a checkout are kept until they pass (`bin/gradle-red`). A build that starts beside others gets `--max-workers=4` per slot (`$GRADLE_SLOT_WORKERS`, `~/.config/gradle-slots/workers`, 0 for off) and waits while less than 10 GB of memory is available (`$GRADLE_SLOT_MEM_GB`, `~/.config/gradle-slots/mem-gb`, 0 for off); one line per job goes to `~/.local/state/gradle-slots/jobs.tsv` |
| `bin/apk-store` | Keeps the debug and staging APKs that `gradle-slot` builds from a clean commit, in `~/.cache/apk-store`, so any session installs an older version instead of building it: `get COMMIT [--type staging] [--abi arm64-v8a]` prints the path, `ls`, `put FILE NAME` for a patched or signed build. 5 GB (`$APK_STORE_GB`), longest unused go first. `bin/test_apk_store.sh` tests it |
| `bin/gradle-slot-report` | Reads that log: waits, hold times beside and without other builds, how busy the CPU was (`--days N`). The reasons, the baseline and the change log are in `docs/gradle-slots.md` |
| `bin/pace-report` | Work minutes per change at equal size, late fixes, and beside them suites, device time, reviews. `--at DATE` compares the days before and after a change to the pipeline |
| `bin/gradle-orphans` | Lists Gradle test workers whose daemon is gone and, with `--kill`, stops them; `/wrap-up` runs it |
| `bin/cx`, `bin/cx-prompts/` | `stamp` records a review for the merge gate (`--kind small` lets a few lines on top of a reviewed commit through and refuses more: `docs/review-rounds.md`). Codex jobs with a standard brief, run by hand: `review` (a Codex review), `device` (goal-level device checks), `asset` (images, icons, glyphs; `--manual` plus `collect` for images the user generates by hand), `image` (NanoGPT image models from a brief's prompt, also used by `asset` when Codex is out; exit 76 at the 100 a day limit), `limits`, `stamp`; `review` falls back to headless Claude (`~/.claude_lib`, then own account); exit 75 when every reviewer is out |
| `bench/cx-review/` | Benchmark of code reviewers for `cx review` (Claude models and efforts against Codex, blind judge); it set the fallback reviewer |
| `bin/cc-usage`, `usage/` | Tokens, list-price cost and time per agent across sessions and every `~/.claude*` profile (`CC_USAGE_CONFIG_DIRS` restricts): `collect`, `report [--profile] [--html]` |
| `hooks/usage-collect.py` | SessionEnd / SubagentStop hook that runs `cc-usage collect`; linked and enabled by the installer |
| `hooks/stop-servers.py` | SessionEnd hook: stops the servers the session started from its scratch folder and left running, and names them to the user |
| `hooks/herdr-resume.py` | SessionStart, Stop and SessionEnd hook: after a reboot Herdr's desktop app reopens each Claude session in its terminal, with its account and these launch flags: `--permission-mode`, `--dangerously-skip-permissions` and its `--allow-` form, `--model`, `--effort`, `--agent`, `--settings`, `--setting-sources` (no others), through fish so it finds the same programs. Not installed in a profile that sets `ANTHROPIC_BASE_URL`, whose key may come from the command that started it. One that was cut off mid-task or waited for background work is told "Continue if you have any pending tasks"; an idle one just opens; one the user quit stays closed. `hooks/test_herdr_resume.py` tests it |
| `bin/xfer` | Moves files between the user's devices through a Cloudflare R2 bucket (rclone): `put`, `get KEY` (deletes it from R2 after, unless `--keep`), `ls`, `rm`, `url KEY [--put]` (a signed download or upload link for curl), `setup` (asks for the R2 keys), `push HOST...` (copies the script and its config to another device). `ad` sends large files to and from Tailscale targets through it. `bin/test_xfer.sh` tests it against a local folder |
| `bin/claude-memory-link` | Shares auto-memory across every `~/.claude*` home whose models are Anthropic's: one copy per project in `~/.claude-memory/`, symlinked into each home; run by a SessionStart hook the installer adds |
| `docs/usage-tracking.md` | What is measured, how cost is computed, its limits |
| `skills/agent-browser/`, `bin/ab-dashboard`, `systemd/agent-browser-dashboard.service` | The browser for agents: one session per task, sign-ins kept under a restore key, and a dashboard where the user watches a session or signs in. The dashboard runs on 127.0.0.1:4848, reached over `tailscale serve` on 4849; `ab-dashboard` prints its private link |
| `skills/wrap-up/` | `/wrap-up`: land or park a session's branches, remove its worktrees, stop orphaned Gradle workers and file small leftovers in the repo's leftovers issue |
| `bin/leftovers` | Keeps a repo's small leftovers in the description of one GitHub issue (`git config claude.leftoversIssue N`): normal ones by area, rare cases and code chores in two closed folds. `show`, `reviews` (this session's kept review reports), `update --add FILE --done TEXT`, which also removes ticked items; sessions on one machine take turns. `bin/test_leftovers.py` tests it with a fake `gh` |
| `fish/claude-images.fish` | Sets `CLAUDE_CODE_FORCE_TERMINAL_IMAGES=1` in herdr-core shells, where Claude Code's image check fails though the clients draw pictures |
| `bin/agent-tidy`, `systemd/agent-tidy.*` | Daily cleanup of merged, idle agent worktrees, and of APKs and traces two days old in the scratch folders, and of files a day old in Gradle's temp folder (dry run unless `--apply`; timer off by default). `bin/test_agent_tidy.sh` tests it in a throwaway home |
| `gradle/small-build-cache.gradle` | Gradle init script: build cache entries unused for two days go (Gradle's default is seven) |
| `android/` | Optional module, see below |

## Install

```bash
./install.sh             # core
./install.sh --android   # core plus the Android module
```

It installs into `$CLAUDE_CONFIG_DIR` when that is set and into `~/.claude` otherwise; for
several profiles, run it once per profile (`CLAUDE_CONFIG_DIR=~/.claude_x ./install.sh`; from inside a
Claude session that variable is already set to the session's own profile, so name `~/.claude`
explicitly too), or link each profile's `agents`, `skills`, `rules`,
`output-styles` and `CLAUDE.md` to one of them and merge the settings below by hand. It is safe to re-run and touches
only the config directory, `~/.local/bin`, `~/.config/systemd/user`, `~/.config/fish/conf.d` and `~/.config/ad`. Files are symlinked into place; a real file already at a target is moved aside to
`<name>.bak`. It also merges these into `~/.claude/settings.json` (the old file is kept as
`settings.json.bak`, every other key is preserved): the pkill-gate, wait-loop-gate, gradle-gate,
gradle-failures, review-gate, review-order-gate and usage-collect hooks, `outputStyle` (`Plain`, unless one is set), and `skillOverrides` setting `mattpocock-skills:diagnosing-bugs` to `user-invocable-only` (its
description matches every bug report and it stops for a scripted reproduction; `/diagnosing-bugs`
still runs it).

The agent-tidy timer is off by default: `systemctl --user enable --now agent-tidy.timer`.

## Dependencies

`mattpocock-skills` from the official marketplace, used for `grilling`, `domain-modeling` and its
other skills. The installer runs
`claude plugin install mattpocock-skills@claude-plugins-official` when `claude` is on your PATH,
and prints the command if that fails.

The agent-browser skill needs [agent-browser](https://github.com/vercel-labs/agent-browser)
(`npm i -g agent-browser && agent-browser install`). The installer enables its dashboard service
and writes `~/.config/agent-browser/dashboard.env` with this machine's Tailscale address; to open
the dashboard from other devices, run `tailscale serve --bg --https=4849 http://127.0.0.1:4848`.

## Android module

`./install.sh --android` adds:

- `ad` (`android/skills/android-control/`): drives a device over adb. Fast steps (tap, type,
  swipe, look, zoom, frame capture), user conditions (dark mode, font size, locale, airplane),
  installs, logs, and `runas` into a debuggable app. Devices may be local, or named in
  `~/.config/ad/targets` and reached over Tailscale; large files to and from those go through R2.
  Wiping an app (`install --fresh`, `clear`, `uninstall`) is refused on anything but an emulator or a test device
  marked `wipe=ok`.
  `test_ad.sh` tests it with a fake adb.
- Device leases: one driver per device at a time across sessions; anything that changes a device
  needs its lease.
- A ban per emulator: `ad -s NAME ban` keeps every session off it, its lease's holder included, until
  `ad -s NAME allow`. The device list in herdr-nightglass has a glyph for it.
- An emulator pool of two slots (`android/systemd/`). `local-1` keeps its installs and stays up; a reaper
  timer stops the others 30 minutes after their last lease ended (`AD_EMU_KEEP_MIN`). Their throwaway disks
  are in `~/.cache/emulator-tmp`, not in `/tmp`, which may be memory. Enable with
  `systemctl --user enable --now emu-reaper.timer`; edit the unit's AVD names and SDK path for your machine.
- `device-checker` (`android/agents/`): a subagent that checks a change the way an end user meets
  it and reports with evidence. Hand device-level goals to it, before or after a merge.
- `android/rules/android.md`: Android rules, linked to `~/.claude/rules/`.

An app opts into faster, cheaper checks with a `docs/agents/device-map.md` in its repository
(package, build and install, how to reach each screen); `ad` and `device-checker` read it when
present. Edit `~/.config/ad/targets` (copied from `android/targets.example`) to name your devices.

On the machine that runs the emulators, install scrcpy (4.0 or newer), python3 and ffmpeg yourself; `install.sh
--android` names any that are missing. scrcpy and python3 carry the live emulator view in the Herdr Nightglass
layout, which opens beside an agent's pane while it holds a lease. ffmpeg is for `ad record` and `ad frames`.

## Not included

- Per-account settings beyond the merged keys, and credentials.
- Memory and transcripts.
- The private model-performance ledger.

## Setting up a repo

Name the branch work merges into, once per clone, so the merge gate knows what to guard:

```bash
git config claude.mainBranch v2-redesign          # termux-launcher
git config --add claude.noReviewBranch dev        # a long-lived branch that merges in reviewed already
```
