#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny a polling loop on a process or a log.

Denied: an `until` or `while` loop that uses `pgrep` in its condition or body, or one that polls
with `grep -q` together with `sleep`. `pgrep -f` matches the loop's own `bash -c` command line, so
such a loop never ends, and any such loop outlives the job it waits for and blocks the shell.
Allowed: a single `pgrep` outside a loop, `while read` loops over input, `for` loops, `grep -q`
without a loop. A string handed to another shell (`ssh host '...'`, `bash -c '...'`) is checked
the same way. Fails open: a command it cannot read is allowed.
"""
import json
import re
import shlex
import sys

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}
# Commands whose string argument is run by another shell.
RUNNERS = {"ssh", "bash", "sh", "zsh", "dash", "su", "adb", "runas"}
# Words after which the next word is a command.
LEADERS = {"until", "while", "do", "then", "else", "elif", "!", "{", "time"}
GREPS = {"grep", "egrep", "fgrep", "rg"}


def has_wait_loop(command):
    """True when command holds an until/while loop that polls with pgrep, or grep -q plus sleep."""
    lex = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True
    lex.commenters = ""
    tokens = list(lex)
    stack = []  # one [kind, saw_grep_q, saw_sleep] per open loop
    starts, runner = True, False
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in SEPARATORS:
            starts, runner = True, False
            i += 1
            continue
        base = t.rsplit("/", 1)[-1]
        if not starts:
            if runner and " " in t and has_wait_loop(t):
                return True
            i += 1
            continue
        if base in LEADERS:
            if base in ("until", "while"):
                stack.append([base, False, False])
            i += 1
            continue  # the next word is still a command
        starts = False
        runner = base in RUNNERS
        polling = [e for e in stack if e[0] in ("until", "while")]
        if base in ("for", "select"):
            stack.append([base, False, False])
        elif base == "done":
            if stack:
                kind, grep_q, slept = stack.pop()
                if kind in ("until", "while") and grep_q and slept:
                    return True
        elif base == "pgrep" and polling:
            return True
        elif base == "sleep":
            for e in polling:
                e[2] = True
        elif base in GREPS and polling:
            j = i + 1
            while j < len(tokens) and tokens[j] not in SEPARATORS:
                a = tokens[j]
                if a in ("--quiet", "--silent") or (re.match(r"-[A-Za-z]+$", a) and "q" in a):
                    for e in polling:
                        e[1] = True
                j += 1
        i += 1
    # An unterminated loop (cut-off command) is judged on what it holds so far.
    return any(k in ("until", "while") and g and s for k, g, s in stack)


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        command = (d.get("tool_input") or {}).get("command") or ""
        if not re.search(r"\b(until|while)\b", command):
            return
        hit = has_wait_loop(command)
    except Exception:
        return
    if hit:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "A polling loop on a process or a log (until/while with pgrep, or grep -q with "
                "sleep) outlives the job it waits for and blocks the shell; `pgrep -f` also "
                "matches the loop's own command line, so it never ends. Instead run the job with "
                "`run_in_background` and wait for its completion notice, or run it in the "
                "foreground with `timeout: 600000` (10 minutes, the Bash tool's maximum)."),
        }}, sys.stdout)


if __name__ == "__main__":
    main()
