#!/usr/bin/env python3
"""herdr-resume.py cases: a stand-in `claude` in a terminal of its own, a home of its own, no Herdr."""
import base64
import hashlib
import json
import os
import pty
import shutil
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "herdr-resume.py")
TOKEN, ID = "t" * 32, "11111111-2222-3333-4444-555555555555"
T = tempfile.mkdtemp()
HOME, WORK, BIN = (os.path.join(T, d) for d in ("home", "work dir", "bin"))
for d in (HOME, WORK, BIN):
    os.mkdir(d)
with open(f"{BIN}/claude", "w") as f:  # as Claude Code does it: the hook's output is caught, its terminal is not its own
    f.write('#!/bin/bash\n[ -n "$EVENT" ] || { printf "%s\\n" "${CLAUDE_CONFIG_DIR-unset}${FROM_FISH:+ fish}" "$@"; exit; }\n'
            'setsid -w sh -c "$HOOK" >"$HOME/out" 2>&1 <<<"$EVENT"; echo "rc=$? out=[$(cat "$HOME/out")] pid=$$"\n')
os.chmod(f"{BIN}/claude", 0o755)
with open(f"{BIN}/fish", "w") as f:  # as the user's: it puts something in the environment, then runs the words it got
    f.write('#!/bin/bash\n[ "$1 $2 $3" = "-c exec \\$argv --" ] || exit 9\nexport FROM_FISH=yes; exec "${@:4}"\n')
os.chmod(f"{BIN}/fish", 0o755)
BASE = {"HOME": HOME, "PATH": f"{BIN}:{os.environ['PATH']}", "HOOK": f"'{HOOK}'"}
NOTE = f"{HOME}/.local/state/claude-resume/{ID}"
failed = 0


def check(what, ok, saw=""):
    global failed
    failed += not ok
    print("ok  " if ok else "FAIL", what, "" if ok else saw)


def hook(event, *args, terminal=True, **env):
    """What the terminal got, as (fields of the report or None, everything)."""
    env = {**BASE, "OSC7577_TOKEN": TOKEN, "EVENT": json.dumps({"session_id": ID, **event}), **env}
    env = {k: v for k, v in env.items() if v is not None}
    if not terminal:
        return None, subprocess.run(["claude", *args], env=env, cwd=WORK, capture_output=True, text=True).stdout
    master, slave = pty.openpty()
    p = subprocess.Popen(["claude", *args], env=env, cwd=WORK, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    got = b""
    try:
        while part := os.read(master, 65536):
            got += part
    except OSError:
        pass
    p.wait()
    os.close(master)
    got = got.decode()
    if "\033]7577;" not in got:
        return None, got
    body, mac = got.split("\033]7577;", 1)[1].split("\033\\", 1)[0].rsplit(":mac=", 1)
    fields = dict(w.split("=", 1) for w in body.split(":"))
    fields["signed"] = mac == hashlib.sha256(f"{body}:{TOKEN}".encode()).hexdigest()
    fields["own"] = f"pid={fields['pid']}" in got.replace("\r", "").split("\n")[-2]
    for k in ("argv", "cwd"):
        if k in fields:
            fields[k] = [base64.b64decode(w).decode() for w in fields[k].split(",")]
    return fields, got


START = {"hook_event_name": "SessionStart", "source": "startup"}
r, got = hook(START)
check("a session's start reports the launcher", r and r["argv"] == [HOOK, "--session", ID], got)
check("signed with the terminal's token", r and r["signed"], got)
check("as Claude's own, from its folder", r and r["own"] and r["cwd"] == [WORK], got)
check("and says nothing to Claude", "rc=0 out=[]" in got, got)
r, got = hook(START, "--resume", ID, "--permission-mode", "auto", "--model=opus", "--dangerously-skip-permissions", "fix it",
              CLAUDE_CONFIG_DIR=f"{HOME}/.claude_x")
check("the account and the launch flags go along, a prompt and --resume don't", r and r["argv"] == [
    HOOK, "--config", f"{HOME}/.claude_x", "--session", ID, "--permission-mode", "auto", "--model=opus", "--dangerously-skip-permissions"], got)
r, got = hook(START, "--", "--model", "x")
check("a prompt after -- is not read as flags", r and r["argv"] == [HOOK, "--session", ID], got)
check("a `claude -p` helper in the same terminal reports nothing", hook(START, "-p", "hi")[0] is None)
got = hook(START, terminal=False)[1]
check("nor does a session without a terminal", "7577" not in got and "rc=0 out=[]" in got, got)
r, got = hook(START, OSC7577_TOKEN=None)
check("nor one outside Herdr", r is None and "rc=0 out=[]" in got, got)

hook({"hook_event_name": "Stop", "background_tasks": [{"id": "b1", "type": "shell", "status": "running"}]})
check("background work is noted", os.path.exists(NOTE))
hook({"hook_event_name": "Stop", "background_tasks": []})
check("and the note goes when it is done", not os.path.exists(NOTE))
hook({"hook_event_name": "Stop", "background_tasks": [{"id": "b1"}]})
check("the machine going down keeps the command", hook({"hook_event_name": "SessionEnd", "reason": "other"})[0] is None and os.path.exists(NOTE))
r, got = hook({"hook_event_name": "SessionEnd", "reason": "prompt_input_exit"})
check("quitting takes it back, with the note", r and r.get("clear") == "1" and r["signed"] and not os.path.exists(NOTE), got)


def launched(entries, config=None, *kept):
    home = config or f"{HOME}/.claude"
    shutil.rmtree(f"{home}/projects", ignore_errors=True)
    if entries is not None:
        os.makedirs(f"{home}/projects/-p")
        with open(f"{home}/projects/-p/{ID}.jsonl", "w") as f:
            f.write("\n".join(e if isinstance(e, str) else json.dumps(e) for e in entries))
    out = subprocess.run([HOOK, *(["--config", config] if config else []), "--session", ID, *kept],
                         env={**BASE, "CLAUDE_CONFIG_DIR": "/left/over"}, capture_output=True, text=True)
    return out.stdout.splitlines() or [out.stderr]


def user(c, **k): return {"type": "user", "message": {"content": c}, **k}
def said(stop, *parts, **k): return {"type": "assistant", "message": {"stop_reason": stop, "content": list(parts)}, **k}


TEXT, CALL = {"type": "text", "text": "x"}, {"type": "tool_use", "name": "Bash"}
RESULT = [{"type": "tool_result", "content": "x"}]
DONE, GO = [user("do it"), said("end_turn", TEXT)], "Continue if you have any pending tasks"
IDLE, BUSY = ["unset fish", "--resume", ID], ["unset fish", "--resume", ID, GO]
for what, entries, want in (
    ("a finished session just opens", DONE, IDLE),
    ("one cut off in a tool call goes on", DONE + [user("more"), said("tool_use", CALL)], BUSY),
    ("so does one cut off before its answer to a result", [said("tool_use", CALL), user(RESULT)], BUSY),
    ("or to a prompt", DONE + [user("more")], BUSY),
    ("or by an API error", [user("do it"), said("stop_sequence", TEXT, isApiErrorMessage=True)], BUSY),
    ("one the user stopped with Esc just opens", DONE + [user("more"), user([{"type": "text", "text": "[Request interrupted by user for tool use]"}])], IDLE),
    ("a command after the last answer changes nothing", DONE + [user("<command-name>/model</command-name>"), user("<local-command-stdout>ok")], IDLE),
    ("a skill nobody answered yet goes on", DONE + [user("<command-message>wrap-up</command-message>"), user("the skill", isMeta=True)], BUSY),
    ("nor do a helper's entries, notes and a line cut short", DONE + [user("x", isSidechain=True), user("x", isMeta=True), {"type": "system"}, '{"type":"us'], IDLE),
    ("a finished session summed up later is still finished", DONE + [user("This session is being continued", isCompactSummary=True)], IDLE),
    ("one summed up in the middle of a turn goes on", [said("tool_use", CALL), user(RESULT), user("This session is being continued", isCompactSummary=True)], BUSY),
    ("Claude Code's filler is not an answer", [user("do it"), {"type": "assistant", "message": {"model": "<synthetic>", "stop_reason": "stop_sequence", "content": [TEXT]}}], BUSY),
    ("a session nothing was said in opens as a new one", None, ["unset fish"]),
):
    got = launched(entries)
    check(what, got == want, got)
os.makedirs(os.path.dirname(NOTE), exist_ok=True)
open(NOTE, "w").close()
check("a finished session that waited for background work goes on", launched(DONE) == BUSY)
os.remove(NOTE)
got = launched(DONE, f"{HOME}/.claude_x", "--permission-mode", "auto")
check("the account and the flags are back", got == [f"{HOME}/.claude_x fish", "--permission-mode", "auto", "--resume", ID], got)

shutil.rmtree(T)
sys.exit(1 if failed else 0)
