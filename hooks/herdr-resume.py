#!/usr/bin/env python3
"""Claude Code comes back in its Herdr terminal after a reboot, and goes on only if it was busy.

Herdr's core (`hc`) reopens a lost terminal with the command its program reported (OSC 7577), and with an
empty shell when it reported none. Claude Code reports none (2.1.358), so this file does, in two roles:

  hook (no arguments, JSON on stdin)
    SessionStart  reports this file with the session's id, account and the launch flags below as the resume command
    Stop          notes whether background work still runs, which the transcript does not show
    SessionEnd    takes the command back when the user quit, so a closed session stays closed
  launcher (herdr-resume.py [--config DIR] --session ID [claude flags]), run by Herdr in the new terminal
    starts `claude --resume ID`, with MESSAGE only when the session was cut off in the middle of a turn or
    while it waited for background work. An idle session just opens, which costs nothing. It goes through fish
    where there is one: Herdr runs the launcher with its core's bare environment, in which a session would miss
    ~/.local/bin and everything else the user's fish sets.

Only a session the user sees is reported: a `claude -p` helper runs the same hooks inside its parent's
terminal, and its command would replace the parent's. Hooks have no terminal of their own, and their
`terminalSequence` output does not allow OSC 7577, so the report goes to the terminal Claude itself writes to.

Linux only (/proc). The hook always exits 0 and prints nothing.
"""
import base64
import glob
import hashlib
import json
import os
import shutil
import sys
import time

MESSAGE = "Continue if you have any pending tasks"
# Launch flags worth keeping. What the session itself stores, or what only made sense once (a prompt, --resume,
# --continue, --fork-session), is left out.
WITH_VALUE = {"--permission-mode", "--model", "--effort", "--agent", "--settings", "--setting-sources"}
ALONE = {"--dangerously-skip-permissions", "--allow-dangerously-skip-permissions"}
QUIT = {"prompt_input_exit", "logout"}
OLD = 30 * 86400


# ---- background work, noted per session ----
def notes():
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "claude-resume")


def note(session, on):
    path = os.path.join(notes(), session)
    if on:
        os.makedirs(notes(), exist_ok=True)
        with open(path, "w"):
            pass
    elif os.path.exists(path):
        os.remove(path)


def prune():
    for path in glob.glob(os.path.join(notes(), "*")):
        if time.time() - os.path.getmtime(path) > OLD:
            os.remove(path)


# ---- hook ----
def words(pid):
    with open(f"/proc/{pid}/cmdline", "rb") as f:
        return [w.decode("utf-8", "surrogateescape") for w in f.read().split(b"\0")[:-1]]


def claude():
    """(pid, terminal) of the Claude Code this hook runs in, None when the user does not see it."""
    pid = os.getppid()
    while pid > 1:
        with open(f"/proc/{pid}/stat") as f:
            name, rest = f.read().split("(", 1)[1].rsplit(")", 1)
        if name == "claude":
            tty = os.readlink(f"/proc/{pid}/fd/1")
            seen = tty.startswith("/dev/pts/") and os.readlink(f"/proc/{pid}/fd/0") == tty
            return (pid, tty) if seen and not {"-p", "--print"} & set(words(pid)) else None
        pid = int(rest.split()[1])
    return None


def flags(argv):
    kept, i = [], 0
    while i < len(argv):
        word = argv[i]
        if word == "--":
            break
        if word in ALONE or (word.startswith("--") and word.split("=", 1)[0] in WITH_VALUE and "=" in word):
            kept.append(word)
        elif word in WITH_VALUE and i + 1 < len(argv):
            kept += argv[i:i + 2]
            i += 1
        i += 1
    return kept


def send(pid, tty, *pairs):
    b64 = lambda s: base64.b64encode(s.encode("utf-8", "surrogateescape")).decode()
    body = ":".join([f"pid={pid}", f"time={int(time.time())}"]
                    + [f"{k}=" + (v if isinstance(v, str) else ",".join(map(b64, v))) for k, v in pairs])
    mac = hashlib.sha256(f"{body}:{os.environ['OSC7577_TOKEN']}".encode()).hexdigest()
    fd = os.open(tty, os.O_WRONLY | os.O_NOCTTY)
    try:
        os.write(fd, f"\033]7577;{body}:mac={mac}\033\\".encode())  # one write, so Claude's own output can't split it
    finally:
        os.close(fd)


def hook():
    event = json.load(sys.stdin)
    session, name = event.get("session_id"), event.get("hook_event_name")
    if not session or not os.environ.get("OSC7577_TOKEN"):
        return
    me = claude()
    if not me:
        return
    if name == "SessionStart":
        prune()
        config = os.environ.get("CLAUDE_CONFIG_DIR")
        command = [os.path.abspath(__file__), *(["--config", config] if config else []), "--session", session]
        send(*me, ("argv", command + flags(words(me[0])[1:])), ("cwd", [os.readlink(f"/proc/{me[0]}/cwd")]))
    elif name == "Stop":
        note(session, bool(event.get("background_tasks")))
    elif name == "SessionEnd" and event.get("reason") in QUIT:
        note(session, False)
        send(*me, ("clear", "1"))


# ---- launcher ----
def busy(transcript):
    """Whether the conversation stops in the middle of a turn: a prompt or a tool result nobody answered, a tool
    call without its result, an answer an API error ended. Done, or stopped by the user with Esc: not busy."""
    with open(transcript, "rb") as f:
        lines = f.readlines()
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # cut short by the crash
        if entry.get("type") not in ("user", "assistant"):
            continue
        if entry.get("isSidechain") or entry.get("isMeta") or entry.get("isCompactSummary"):
            continue  # a summary can be written while the session is idle: what stands before it tells
        message = entry.get("message") or {}
        content = message.get("content")
        parts = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
        text = "".join(p.get("text", "") for p in parts if p.get("type") == "text").lstrip()
        if entry["type"] == "assistant":
            if entry.get("isApiErrorMessage"):
                return True
            if message.get("model") == "<synthetic>":
                continue  # Claude Code's own filler
            return message.get("stop_reason") not in ("end_turn", "stop_sequence")
        # A command or a `!` line that only Claude Code answered is no turn. A skill starts with <command-message>.
        return not text.startswith(("[Request interrupted", "<command-name>", "<local-command-", "<bash-"))
    return False


def launch(argv):
    config = None
    if argv[0] == "--config":
        config, argv = argv[1], argv[2:]
    session, kept = argv[1], argv[2:]
    if config:
        os.environ["CLAUDE_CONFIG_DIR"] = config
    else:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
    command = [shutil.which("claude") or os.path.expanduser("~/.local/bin/claude"), *kept]
    found = glob.glob(os.path.join(glob.escape(config or os.path.expanduser("~/.claude")), "projects", "*", session + ".jsonl"))
    if found:  # else nothing was ever said in it, and --resume would fail: a new session, as it was
        command += ["--resume", session]
        try:
            going = os.path.exists(os.path.join(notes(), session)) or busy(found[0])
        except Exception:
            going = False
        if going:
            command.append(MESSAGE)
    fish = shutil.which("fish")
    if fish:
        command = [fish, "-c", "exec $argv", "--", *command]
    os.execv(command[0], command)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        launch(sys.argv[1:])
    try:
        hook()
    except Exception:
        pass
