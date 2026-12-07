# claude-setup

A pure Claude Code orchestration setup. The main session orchestrates and keeps its context small;
`Explore` (Haiku) does the reading, `fixer` (Sonnet) builds by default, `fixer-opus` (Opus)
takes the named cases that need it, and the main session briefs every worker itself. A
PreToolUse hook enforces who may spawn what: subagents never run on Fable (the main session's
model) and a worker may spawn only Explore. (An Opus `lead` between the two was retired on
2026-11-23; [docs/orchestration.md](docs/orchestration.md) has the numbers.) Everything installs into one
`~/.claude`, with no sudo; the one third-party piece is the mattpocock-skills plugin. An optional Android module adds
device driving for apps.

Start with [docs/orchestration.md](docs/orchestration.md).

## What's here

| Path | What it is |
|---|---|
| `CLAUDE.md` | Global instructions: delegation table, briefs, worktrees and merging |
| `agents/Explore.md` | Read-only scout on Haiku, at medium effort |
| `agents/fixer.head.md`, `fixer-opus.head.md`, `fixer.body.md` | Parts of the two builder agents; the installer joins head and body into `fixer.md` and `fixer-opus.md` |
| `hooks/model-gate.py` | PreToolUse gate on `Agent` and `Workflow` calls |
| `hooks/resume-gate.py` | PreToolUse hook on `SendMessage`: before a cold worker, or a warm one of 200k tokens or more, is resumed, gives the cost and its handoff, and denies once when a fresh spawn may be cheaper |
| `hooks/pkill-gate.py` | PreToolUse hook on `Bash`: denies `pkill -f PATTERN` and `pgrep -f PATTERN`, which match the shell running them (pkill kills it, pgrep always finds it); a bracket in the pattern (`'[l]ogcat'`) or a saved PID is the way round |
| `hooks/wait-loop-gate.py` | PreToolUse hook on `Bash`: denies an `until`/`while` polling loop on `pgrep` or on `grep -q` with `sleep`, which never ends or outlives its job; use `run_in_background` or `timeout: 600000` |
| `hooks/gradle-gate.py` | PreToolUse hook on `Bash`: denies a bare `./gradlew ...` (use `gradle-slot`) and any `--stop`, which would kill every session's daemons; `--version`/`--help` and `gradle-slot` itself pass |
| `hooks/review-gate.py` | PreToolUse hook on `Bash`: denies merging a worker branch (`worktree-agent-*` or a `.claude/worktrees/` branch) until `cx review`, `cx asset` or `cx stamp` has recorded a review for its head commit |
| `bin/gradle-slot` | Caps concurrent Gradle builds across all sessions and worktrees (3 slots by default; `$GRADLE_SLOTS`, `~/.config/gradle-slots/slots`): `gradle-slot <args>` runs the nearest `gradlew` once a slot is free, `--run -- CMD` runs a suite script in one, `--slots K` takes several, `--status` shows who holds them; flock-based, so a crash frees the slot, and daemons are never touched |
| `bin/cx`, `bin/cx-prompts/` | Codex jobs with a standard brief: `review` (before merge), `device` (goal-level device checks), `asset` (images, icons, glyphs; `--manual` plus `collect` for images the user generates by hand), `image` (NanoGPT image models from a brief's prompt, also used by `asset` when Codex is out; exit 76 at the 100 a day limit), `limits`, `stamp`; `review` falls back to headless Claude (`~/.claude_lib`, then own account); exit 75 when every reviewer is out |
| `bench/cx-review/` | Benchmark of code reviewers for `cx review` (Claude models and efforts against Codex, blind judge); it set the fallback reviewer |
| `docs/orchestration.md` | How the pieces fit together |
| `bin/cc-usage`, `usage/` | Tokens, list-price cost, time and outcome per agent across sessions and every `~/.claude*` profile (`CC_USAGE_CONFIG_DIRS` restricts): `collect`, `outcome`, `report [--profile] [--html]` |
| `hooks/usage-collect.py` | SessionEnd / SubagentStop hook that runs `cc-usage collect`; linked and enabled by the installer |
| `bin/claude-memory-link` | Shares auto-memory across every `~/.claude*` home whose models are Anthropic's: one copy per project in `~/.claude-memory/`, symlinked into each home; run by a SessionStart hook the installer adds |
| `docs/usage-tracking.md` | What is measured, how cost is computed, its limits |
| `skills/delegating/` | Loaded before a brief or a merge: the parts of a brief, worktree rules, the merge review |
| `skills/wrap-up/` | `/wrap-up`: land or park a session's branches and remove its worktrees |
| `skills/grilling/`, `grill-me/`, `grill-with-docs/` | Fork of mattpocock's grilling: AskUserQuestion rounds, with a visual beside each question that needs one |
| `mods/grill-view/` | The pane those visuals draw in (a Claude Code mod), installed from this repo as a local marketplace |
| `fish/claude-images.fish` | Sets `CLAUDE_CODE_FORCE_TERMINAL_IMAGES=1` in herdr-core shells, where Claude Code's image check fails though the clients draw pictures |
| `bin/agent-tidy`, `systemd/agent-tidy.*` | Daily cleanup of merged agent worktrees (dry run unless `--apply`; timer off by default) |
| `android/` | Optional module, see below |

## Install

```bash
./install.sh             # core
./install.sh --android   # core plus the Android module
```

It installs into `$CLAUDE_CONFIG_DIR` when that is set and into `~/.claude` otherwise; for
several profiles, run it once per profile (`CLAUDE_CONFIG_DIR=~/.claude_x ./install.sh`; from inside a
Claude session that variable is already set to the session's own profile, so name `~/.claude`
explicitly too), or link each profile's `agents`, `skills`, `rules` and
`CLAUDE.md` to one of them and merge the settings below by hand. It is safe to re-run and touches
only the config directory, `~/.local/bin`, `~/.config/systemd/user`, `~/.config/fish/conf.d` and `~/.config/ad`. Files are symlinked into place; a real file already at a target is moved aside to
`<name>.bak`. It also merges these into `~/.claude/settings.json` (the old file is kept as
`settings.json.bak`, every other key is preserved): `CLAUDE_CODE_SUBAGENT_MODEL=sonnet`,
`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=2` (main, fixer, Explore), the model-gate hook with `onFailure: block`,
the resume-gate, pkill-gate, wait-loop-gate, gradle-gate and usage-collect hooks, and `skillOverrides` setting `mattpocock-skills:diagnosing-bugs` to `user-invocable-only` (its
description matches every bug report and it stops for a scripted reproduction; `/diagnosing-bugs`
still runs it) and mattpocock's `grilling`, `grill-me` and `grill-with-docs` to `off` (this repo's
forks replace them). It adds this repo as the `claude-setup` plugin marketplace and installs
`grill-view` from it; the plugin is read from `mods/grill-view` itself, so an edit there reaches a
session at `/reload-plugins`.

`fixer.md` and `fixer-opus.md` are generated files, not links. Edit the parts under `agents/` in
this repo and re-run `./install.sh`.

The agent-tidy timer is off by default: `systemctl --user enable --now agent-tidy.timer`.

## The one dependency

`mattpocock-skills` from the official marketplace, used for `domain-modeling` (which
`grill-with-docs` calls) and its other skills. The installer runs
`claude plugin install mattpocock-skills@claude-plugins-official` when `claude` is on your PATH,
and prints the command if that fails.

## Android module

`./install.sh --android` adds:

- `ad` (`android/skills/android-control/`): drives a device over adb. Fast steps (tap, type,
  swipe, look, zoom, frame capture), user conditions (dark mode, font size, locale, airplane),
  installs, logs, and `runas` into a debuggable app. Devices may be local, or named in
  `~/.config/ad/targets` and reached over Tailscale.
- Device leases: one driver per device at a time across sessions; anything that changes a device
  needs its lease.
- An emulator pool of two slots (`android/systemd/`), with a reaper timer that stops an emulator
  left up with no live lease. Enable with `systemctl --user enable --now emu-reaper.timer`; edit
  the unit's AVD names and SDK path for your machine.
- `device-checker` (`android/agents/`): a subagent that checks a change the way an end user meets
  it and reports with evidence. Hand device-level goals to it.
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

## What is policy and what is Claude Code

Claude Code allows a subagent on any model and lets subagents spawn subagents up to the spawn
depth. "Subagents never run on Fable", "a worker spawns only Explore" and "nobody spawns `lead`" are this setup's rules, enforced by `hooks/model-gate.py`, which
fails closed. The model tiers (Haiku reads, Sonnet builds, Opus judges) are a choice, not an
Anthropic recommendation.

Checked on Claude Code 2.1.322. The setup uses `onFailure` on a hook, `maxTurns` and `effort` in
agent files, path-scoped rules, the `agent_type` field of hook input and the Agent tool's
`effort` input; the hooks page gives 2.1.295 as the first version with `onFailure`. Two things it
relies on are not in the docs: the Agent tool's `effort` input (present in the tool's schema) and
the shape of the transcript lines the gate reads the main session's model from.
