#!/usr/bin/env bash
# Install the Claude setup into the Claude config directory (safe to re-run).
#   ./install.sh [--android]
# The config directory is $CLAUDE_CONFIG_DIR when set, else ~/.claude. Run it once per profile:
#   CLAUDE_CONFIG_DIR=~/.claude_work ./install.sh
# Touches only that directory, ~/.local/bin, ~/.config/systemd/user, ~/.config/fish/conf.d,
# ~/.config/agent-browser, ~/.config/ad and ~/.gradle/init.d.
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
link agents/code-reviewer.md "$CLAUDE/agents/code-reviewer.md"
# Explore on Haiku and every other subagent without its own model on Sonnet (section 2), from the
# model-performance ledger. Only in a profile whose models are Anthropic's: a profile that points
# ANTHROPIC_BASE_URL elsewhere maps haiku and sonnet to other providers' models, so it keeps the
# built-ins on its own main model.
ANTHROPIC_MODELS="$(python3 -c 'import json,sys
try: env=json.load(open(sys.argv[1])).get("env",{})
except Exception: env={}
print(0 if env.get("ANTHROPIC_BASE_URL") else 1)' "$CLAUDE/settings.json")"
if [ "$ANTHROPIC_MODELS" = 1 ]; then
  link agents/Explore.md "$CLAUDE/agents/Explore.md"
else
  echo "skipped agents/Explore.md: $CLAUDE/settings.json sets ANTHROPIC_BASE_URL"
fi
link skills/wrap-up "$CLAUDE/skills/wrap-up"
link skills/pre-merge-review "$CLAUDE/skills/pre-merge-review"
link skills/improve-architecture "$CLAUDE/skills/improve-architecture"
# How Claude writes to the user (section 2 selects it).
link output-styles/plain.md "$CLAUDE/output-styles/plain.md"
link bin/agent-tidy "$HOME/.local/bin/agent-tidy"
# Every Gradle build of this user reads it.
link gradle/small-build-cache.gradle "${GRADLE_USER_HOME:-$HOME/.gradle}/init.d/small-build-cache.gradle"
link bin/cc-usage "$HOME/.local/bin/cc-usage"
link bin/cx "$HOME/.local/bin/cx"
link bin/claude-memory-link "$HOME/.local/bin/claude-memory-link"
link bin/leftovers "$HOME/.local/bin/leftovers"
link bin/xfer "$HOME/.local/bin/xfer"
command -v rclone >/dev/null || echo "note: bin/xfer needs rclone (pacman -S rclone), then xfer setup"
link hooks/usage-collect.py "$CLAUDE/hooks/usage-collect.py"
link hooks/stop-servers.py "$CLAUDE/hooks/stop-servers.py"
link hooks/herdr-resume.py "$CLAUDE/hooks/herdr-resume.py"
link hooks/pkill-gate.py "$CLAUDE/hooks/pkill-gate.py"
link hooks/wait-loop-gate.py "$CLAUDE/hooks/wait-loop-gate.py"
link hooks/gradle-gate.py "$CLAUDE/hooks/gradle-gate.py"
link hooks/gradle-failures.sh "$CLAUDE/hooks/gradle-failures.sh"
link bin/gradle-slot "$HOME/.local/bin/gradle-slot"
link bin/gradle-slot-report "$HOME/.local/bin/gradle-slot-report"
link bin/pace-report "$HOME/.local/bin/pace-report"
link bin/apk-store "$HOME/.local/bin/apk-store"
link bin/gradle-orphans "$HOME/.local/bin/gradle-orphans"
# Pictures on for Claude Code inside herdr-core terminals (fish/claude-images.fish).
link fish/claude-images.fish "$HOME/.config/fish/conf.d/50-claude-images.fish"
# agent-browser replaced terminal-browser: take away the links earlier installs made for it.
for old in "$HOME/.config/fish/conf.d/50-terminal-browser.fish" "$UNITS/herdr-tb.service"; do
  if [ -L "$old" ] && [[ "$(readlink "$old")" == "$R/"* ]]; then
    if [[ "$old" == *.service ]] && command -v systemctl >/dev/null 2>&1 && [ "${CLAUDE_SETUP_NO_SYSTEM:-}" != 1 ]; then
      systemctl --user disable --now "$(basename "$old")" 2>/dev/null || true
    fi
    rm "$old"; echo "removed $old"
  fi
done
link hooks/review-gate.py "$CLAUDE/hooks/review-gate.py"
link hooks/review-order-gate.py "$CLAUDE/hooks/review-order-gate.py"
link systemd/agent-tidy.service "$UNITS/agent-tidy.service"
link systemd/agent-tidy.timer "$UNITS/agent-tidy.timer"
# The browser for agents (skills/agent-browser) and the dashboard the user watches it on.
link skills/agent-browser "$CLAUDE/skills/agent-browser"
link bin/ab-dashboard "$HOME/.local/bin/ab-dashboard"
link systemd/agent-browser-dashboard.service "$UNITS/agent-browser-dashboard.service"

# 2. Merge the settings this setup needs, keeping every other key.
SETTINGS="$CLAUDE/settings.json"
[ -f "$SETTINGS" ] || echo '{}' > "$SETTINGS"
python3 - "$SETTINGS" "$CLAUDE" "$ANDROID" <<'PY'
import json, shutil, sys
path, config_dir, android = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
with open(path) as f:
    text = f.read()
data = json.loads(text) if text.strip() else {}
shutil.copyfile(path, path + ".bak")
# The path is written out, so a hook runs the same whichever profile starts the session.
pre = data.setdefault("hooks", {}).setdefault("PreToolUse", [])
# `pkill -f` from the Bash tool matches its own shell and kills it (hooks/pkill-gate.py). It
# fails open: a command it cannot read runs. An existing entry is kept as it is.
if not any("pkill-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/pkill-gate.py"' % config_dir,
                           "timeout": 10}]})
# A polling loop on a process or a log (until/while with pgrep, or grep -q with sleep) never ends
# or outlives its job, and a long foreground sleep blocks the session (hooks/wait-loop-gate.py). Fails open. An existing entry is kept as it is.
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
# A merge into the main working branch needs a review stamp (hooks/review-gate.py). Fails open.
if not any("review-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/review-gate.py"' % config_dir,
                           "timeout": 10}]})
# A code review waits until the tests of its worktree have passed (hooks/review-order-gate.py). Fails open.
if not any("review-order-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^(Agent|Task)$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/review-order-gate.py"' % config_dir,
                           "timeout": 10}]})
# Raw adb to a device another session holds the `ad` lease on is denied (hooks/device-lease-gate.py).
# Fails open. With the Android module only.
if android and not any("device-lease-gate.py" in h.get("command", "") for entry in pre for h in entry.get("hooks", [])):
    pre.append({"matcher": "^Bash$",
                "hooks": [{"type": "command",
                           "command": 'python3 "%s/hooks/device-lease-gate.py"' % config_dir,
                           "timeout": 10}]})
# The machine's date and time before every prompt. A session otherwise guesses the clock, and a
# hand-over or a memory note then carries the wrong time. One short line of context a turn.
prompts = data["hooks"].setdefault("UserPromptSubmit", [])
if not any("+Now: " in h.get("command", "") for entry in prompts for h in entry.get("hooks", [])):
    prompts.append({"hooks": [{"type": "command",
                               "command": "date '+Now: %A %Y-%m-%d %H:%M %Z'",
                               "timeout": 5}]})
# The session's Gradle builds that failed since its last prompt (hooks/gradle-failures.sh). Silent without one.
if not any("gradle-failures.sh" in h.get("command", "") for entry in prompts for h in entry.get("hooks", [])):
    prompts.append({"hooks": [{"type": "command",
                               "command": 'sh "%s/hooks/gradle-failures.sh"' % config_dir,
                               "timeout": 5}]})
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
# Servers the ended session left running from its scratch folder are stopped (hooks/stop-servers.py).
# An existing entry is kept as it is.
ends = data["hooks"]["SessionEnd"]
if not any("stop-servers.py" in h.get("command", "") for entry in ends for h in entry.get("hooks", [])):
    ends.append({"hooks": [{"type": "command",
                            "command": 'python3 "%s/hooks/stop-servers.py"' % config_dir,
                            "timeout": 10}]})
# After a reboot Herdr reopens the session in its terminal, and it goes on if it was busy
# (hooks/herdr-resume.py). Silent, and nothing outside a Herdr terminal. An existing entry is kept as it is.
# Anthropic-backed profiles only: another provider's key may come from the command that started the session.
for event in ("SessionStart", "Stop", "SessionEnd") if not data.get("env", {}).get("ANTHROPIC_BASE_URL") else ():
    entries = data["hooks"].setdefault(event, [])
    if not any("herdr-resume.py" in h.get("command", "") for entry in entries for h in entry.get("hooks", [])):
        entries.append({"hooks": [{"type": "command",
                                   "command": '"%s/hooks/herdr-resume.py"' % config_dir,
                                   "timeout": 5}]})
# Built-in subagents without a model of their own (general-purpose, the claude catch-all) run on
# Sonnet; Explore keeps its Haiku file and Plan keeps the main model. Anthropic-backed profiles
# only (see section 1). An existing value is kept.
if not data.get("env", {}).get("ANTHROPIC_BASE_URL"):
    data.setdefault("env", {}).setdefault("CLAUDE_CODE_SUBAGENT_MODEL", "sonnet")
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
# The writing style of output-styles/plain.md. An existing choice is kept.
data.setdefault("outputStyle", "Plain")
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
  link hooks/device-lease-gate.py "$CLAUDE/hooks/device-lease-gate.py"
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

# 3 and 4. Plugin dependency and systemd.
if [ "${CLAUDE_SETUP_NO_SYSTEM:-}" != 1 ]; then
  PLUGIN="mattpocock-skills@claude-plugins-official"
  if command -v claude >/dev/null 2>&1; then
    if claude plugin list 2>/dev/null | grep -q "mattpocock-skills"; then
      echo "plugin mattpocock-skills already installed"
    else
      claude plugin install "$PLUGIN" || echo "plugin install failed: run  claude plugin install $PLUGIN"
    fi
  else
    echo "claude not on PATH: later run  claude plugin install $PLUGIN"
  fi
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || echo "systemctl --user daemon-reload failed (no user session?)"
    # The agent-browser dashboard is reached over Tailscale at https://<this machine>:4849,
    # proxied to 4848; it accepts that address only when the env file names it.
    AB_ENV="$HOME/.config/agent-browser/dashboard.env"
    if [ ! -f "$AB_ENV" ] && command -v tailscale >/dev/null 2>&1; then
      host="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
      if [ -n "$host" ]; then
        mkdir -p "$(dirname "$AB_ENV")"
        echo "AGENT_BROWSER_DASHBOARD_ALLOWED_ORIGINS=https://$host:4849" > "$AB_ENV"; echo "wrote $AB_ENV"
      fi
    fi
    if command -v agent-browser >/dev/null 2>&1; then
      systemctl --user enable --now agent-browser-dashboard.service || echo "agent-browser: run  systemctl --user enable --now agent-browser-dashboard.service"
      if command -v tailscale >/dev/null 2>&1 && ! tailscale serve status 2>/dev/null | grep -q ':4849'; then
        echo "agent-browser: to open its dashboard from other devices, run  tailscale serve --bg --https=4849 http://127.0.0.1:4848"
      fi
    else
      echo "agent-browser is not installed: npm i -g agent-browser && agent-browser install"
    fi
  fi
  echo "The agent-tidy timer is off by default. Read what agent-tidy would remove, then: systemctl --user enable --now agent-tidy.timer"
  if [ "$ANDROID" = 1 ]; then
    echo "Android: enable the emulator reaper with: systemctl --user enable --now emu-reaper.timer"
  fi
fi
echo "done."
