#!/usr/bin/env bash
# Install the Claude orchestration setup into the Claude config directory (safe to re-run).
#   ./install.sh [--android]
# The config directory is $CLAUDE_CONFIG_DIR when set, else ~/.claude. Run it once per profile:
#   CLAUDE_CONFIG_DIR=~/.claude_work ./install.sh
# Touches only that directory, ~/.local/bin, ~/.config/systemd/user, ~/.config/fish/conf.d and
# ~/.config/ad.
# Existing real files are moved aside to <name>.bak before a link replaces them.
# CLAUDE_SETUP_NO_SYSTEM=1 skips the plugin install and systemctl (for testing).
set -euo pipefail

ANDROID=0
for a in "$@"; do
  case "$a" in
    --android) ANDROID=1 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "unknown option: $a (usage: ./install.sh [--android])" >&2; exit 2 ;;
  esac
done

R="$(cd "$(dirname "$0")" && pwd)"
CLAUDE="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
CLAUDE="${CLAUDE%/}"
UNITS="$HOME/.config/systemd/user"

link() { # <repo path> <target>
  mkdir -p "$(dirname "$2")"
  if [ -e "$2" ] && [ ! -L "$2" ]; then mv "$2" "$2.bak"; echo "moved aside: $2.bak"; fi
  ln -sfn "$R/$1" "$2"; echo "linked $2"
}

# 1. Core links.
link CLAUDE.md "$CLAUDE/CLAUDE.md"
link agents/Explore.md "$CLAUDE/agents/Explore.md"
# lead is retired (docs/orchestration.md); drop a link an earlier install made.
[ -L "$CLAUDE/agents/lead.md" ] && rm "$CLAUDE/agents/lead.md" && echo "removed retired $CLAUDE/agents/lead.md"
link hooks/model-gate.py "$CLAUDE/hooks/model-gate.py"
link skills/wrap-up "$CLAUDE/skills/wrap-up"
link skills/delegating "$CLAUDE/skills/delegating"
link skills/grilling "$CLAUDE/skills/grilling"
link skills/grill-me "$CLAUDE/skills/grill-me"
link skills/grill-with-docs "$CLAUDE/skills/grill-with-docs"
link bin/agent-tidy "$HOME/.local/bin/agent-tidy"
link bin/cc-usage "$HOME/.local/bin/cc-usage"
link bin/cx "$HOME/.local/bin/cx"
link bin/claude-memory-link "$HOME/.local/bin/claude-memory-link"
link hooks/usage-collect.py "$CLAUDE/hooks/usage-collect.py"
link hooks/resume-gate.py "$CLAUDE/hooks/resume-gate.py"
link hooks/pkill-gate.py "$CLAUDE/hooks/pkill-gate.py"
link hooks/wait-loop-gate.py "$CLAUDE/hooks/wait-loop-gate.py"
link hooks/gradle-gate.py "$CLAUDE/hooks/gradle-gate.py"
link bin/gradle-slot "$HOME/.local/bin/gradle-slot"
# Pictures on for Claude Code inside herdr-core terminals (fish/claude-images.fish).
link fish/claude-images.fish "$HOME/.config/fish/conf.d/50-claude-images.fish"
# terminal-browser beside agents in herdr-core terminals (fish/terminal-browser.fish, herdr-tb).
link fish/terminal-browser.fish "$HOME/.config/fish/conf.d/50-terminal-browser.fish"
link hooks/review-gate.py "$CLAUDE/hooks/review-gate.py"
link systemd/agent-tidy.service "$UNITS/agent-tidy.service"
link systemd/agent-tidy.timer "$UNITS/agent-tidy.timer"
link systemd/herdr-tb.service "$UNITS/herdr-tb.service"

# 2. Generated agents: head + shared body, written to a temp file then moved into place
# (which also replaces any old symlink).
mkdir -p "$CLAUDE/agents"
for pair in "fixer:fixer.head.md" "fixer-opus:fixer-opus.head.md"; do
  name="${pair%%:*}"; head="${pair#*:}"
  tmp="$(mktemp "$CLAUDE/agents/.$name.XXXXXX")"
  cat "$R/agents/$head" "$R/agents/fixer.body.md" > "$tmp"
  chmod 644 "$tmp"
  mv -f "$tmp" "$CLAUDE/agents/$name.md"
  echo "generated $CLAUDE/agents/$name.md"
done
echo "note: fixer.md and fixer-opus.md are generated. Edit the agents/fixer*.md parts in the repo and re-run ./install.sh."

# 3. Merge the settings this setup needs, keeping every other key.
SETTINGS="$CLAUDE/settings.json"
[ -f "$SETTINGS" ] || echo '{}' > "$SETTINGS"
python3 - "$SETTINGS" "$CLAUDE" <<'PY'
import json, shutil, sys
path, config_dir = sys.argv[1], sys.argv[2]
with open(path) as f:
    text = f.read()
data = json.loads(text) if text.strip() else {}
shutil.copyfile(path, path + ".bak")
env = data.setdefault("env", {})
env["CLAUDE_CODE_SUBAGENT_MODEL"] = "sonnet"
# main -> fixer -> Explore is two deep.
env["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"] = "2"
pre = data.setdefault("hooks", {}).setdefault("PreToolUse", [])
gates = [h for entry in pre for h in entry.get("hooks", [])
         if "model-gate.py" in h.get("command", "")]
if not gates:
    # The path is written out, so the hook runs the same whichever profile starts the session.
    gate = {"type": "command",
            "command": 'python3 "%s/hooks/model-gate.py"' % config_dir,
            "timeout": 10}
    pre.append({"matcher": "^(Agent|Workflow)$", "hooks": [gate]})
    gates = [gate]
for gate in gates:
    # A gate that crashes or times out blocks the call instead of letting it through.
    gate["onFailure"] = "block"
# Before resuming a worker, say what a cold resume costs (docs/orchestration.md, "Resuming
# workers"). Advice, not policy: it fails open. An existing entry is kept as it is.
if not any("resume-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^SendMessage$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/resume-gate.py"' % config_dir,
                           "timeout": 10}]})
# `pkill -f` from the Bash tool matches its own shell and kills it (hooks/pkill-gate.py). It
# fails open: a command it cannot read runs. An existing entry is kept as it is.
if not any("pkill-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/pkill-gate.py"' % config_dir,
                           "timeout": 10}]})
# A polling loop on a process or a log (until/while with pgrep, or grep -q with sleep) never ends
# or outlives its job (hooks/wait-loop-gate.py). Fails open. An existing entry is kept as it is.
if not any("wait-loop-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/wait-loop-gate.py"' % config_dir,
                           "timeout": 10}]})
# A bare ./gradlew goes through bin/gradle-slot, and --stop is denied (hooks/gradle-gate.py). Fails
# open. An existing entry is kept as it is.
if not any("gradle-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/gradle-gate.py"' % config_dir,
                           "timeout": 10}]})
# Merging a worker branch needs a review stamp (hooks/review-gate.py, bin/cx). Fails open.
if not any("review-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/review-gate.py"' % config_dir,
                           "timeout": 10}]})
# Collect usage after every session and subagent (docs/usage-tracking.md). The hook always exits 0
# and collects every profile, so it is the same whichever profile's session ends. An entry whose
# command already names usage-collect.py is kept as it is, so a re-run adds no second one.
for event in ("SessionEnd", "SubagentStop"):
    entries = data["hooks"].setdefault(event, [])
    if not any("usage-collect.py" in h.get("command", "")
               for entry in entries for h in entry.get("hooks", [])):
        entries.append({"hooks": [{"type": "command",
                                   "command": 'python3 "%s/hooks/usage-collect.py"' % config_dir,
                                   "timeout": 60}]})
# Share auto-memory across every Anthropic-backed ~/.claude* home (bin/claude-memory-link): each
# session start folds in memory dirs that appeared since and links them. Silent and always exits
# 0, so its output never reaches the session's context. An existing entry is kept as it is.
starts = data["hooks"].setdefault("SessionStart", [])
if not any("claude-memory-link" in h.get("command", "") for entry in starts for h in entry.get("hooks", [])):
    starts.append({"hooks": [{"type": "command",
                              "command": '"$HOME/.local/bin/claude-memory-link" --quiet >/dev/null 2>&1 || true',
                              "timeout": 30}]})
# diagnosing-bugs (mattpocock-skills) matches every bug report and refuses to fix without a
# scripted reproduction; keep it for "diagnose" by hand. An existing choice is kept.
data.setdefault("skillOverrides", {}).setdefault(
    "mattpocock-skills:diagnosing-bugs", "user-invocable-only")
# skills/grilling, grill-me and grill-with-docs fork mattpocock's three; his stay off so the two
# sets never compete to trigger.
for name in ("grilling", "grill-me", "grill-with-docs"):
    data["skillOverrides"]["mattpocock-skills:" + name] = "off"
with open(path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
PY
echo "merged settings into $SETTINGS (previous copy: $SETTINGS.bak)"

# Android module.
if [ "$ANDROID" = 1 ]; then
  link android/agents/device-checker.md "$CLAUDE/agents/device-checker.md"
  link android/skills/android-control "$CLAUDE/skills/android-control"
  link android/rules/android.md "$CLAUDE/rules/android.md"
  for u in "$R"/android/systemd/*; do link "android/systemd/$(basename "$u")" "$UNITS/$(basename "$u")"; done
  if [ ! -f "$HOME/.config/ad/targets" ]; then
    mkdir -p "$HOME/.config/ad"
    cp "$R/android/targets.example" "$HOME/.config/ad/targets"
    echo "created ~/.config/ad/targets: edit it to name your devices"
  fi
  # Not installed here (no sudo): the emulator host needs scrcpy 4.0+ and python3 for the Herdr emulator dock's
  # live view, and ffmpeg for `ad record` and `ad frames`.
  for p in scrcpy python3 ffmpeg; do
    command -v "$p" >/dev/null 2>&1 || echo "Android: $p is not installed (install it with your package manager)"
  done
fi

# 4 and 5. Plugin dependency and systemd.
if [ "${CLAUDE_SETUP_NO_SYSTEM:-}" != 1 ]; then
  PLUGIN="mattpocock-skills@claude-plugins-official"
  if command -v claude >/dev/null 2>&1; then
    if claude plugin list 2>/dev/null | grep -q "mattpocock-skills"; then
      echo "plugin mattpocock-skills already installed"
    else
      claude plugin install "$PLUGIN" || echo "plugin install failed: run  claude plugin install $PLUGIN"
    fi
    # grill-view (mods/grill-view), the grilling skills' pane. This repo is a folder marketplace,
    # so the plugin is read from mods/grill-view itself, not from an installed copy.
    if ! claude plugin marketplace list 2>/dev/null | grep -q "claude-setup"; then
      claude plugin marketplace add "$R" || echo "marketplace add failed: run  claude plugin marketplace add $R"
    fi
    if claude plugin list 2>/dev/null | grep -q "grill-view"; then
      echo "plugin grill-view already installed"
    else
      claude plugin install grill-view@claude-setup || echo "plugin install failed: run  claude plugin install grill-view@claude-setup"
    fi
  else
    echo "claude not on PATH: later run  claude plugin install $PLUGIN"
  fi
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || echo "systemctl --user daemon-reload failed (no user session?)"
    # herdr-tb runs only where herdr-nightglass is checked out (the machine the agents run on).
    if [ -f "$HOME/Projects/herdr-nightglass/tools/herdr-tb/herdr-tb.mjs" ]; then
      systemctl --user enable --now herdr-tb.service || echo "herdr-tb: run  systemctl --user enable --now herdr-tb.service"
    fi
  fi
  echo "The agent-tidy timer is off by default. Enable it with: systemctl --user enable --now agent-tidy.timer"
  if [ "$ANDROID" = 1 ]; then
    echo "Android: enable the emulator reaper with: systemctl --user enable --now emu-reaper.timer"
  fi
fi
echo "done."
