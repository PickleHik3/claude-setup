#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny `pkill -f PATTERN` and `pgrep -f PATTERN` when the pattern can
match its own shell.

`pkill -f` matches full command lines, and the Bash tool runs each command as
`bash -c "<the whole command>"`, so that shell's command line holds the pattern too: pkill kills
the shell it runs in (seen as exit 143/144 with the rest of the command lost), and pgrep always
finds that shell, so its result is always "found". A bracket in the pattern
(`pkill -f '[l]ogcat'`) cannot match its own text, so such a pattern is let through.
Fails open: a command it cannot read is allowed.
"""
import json
import re
import shlex
import sys

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}
# Commands whose string argument is run by another shell.
RUNNERS = {"ssh", "bash", "sh", "zsh", "dash", "su", "adb", "runas"}


def self_matching_pkills(command):
    """The patterns of `pkill -f` calls in command that would match their own shell."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True
    lex.commenters = ""
    tokens = list(lex)
    found = []
    i = 0
    starts_command, runner = True, False
    while i < len(tokens):
        t = tokens[i]
        if t in SEPARATORS:
            starts_command, runner = True, False
            i += 1
            continue
        if starts_command:
            runner = t.rsplit("/", 1)[-1] in RUNNERS
            starts_command = False
        if t.rsplit("/", 1)[-1] not in ("pkill", "pgrep"):
            # A command handed to another shell as one string (ssh host '...', bash -c '...')
            # runs there as `sh -c '<string>'`, so the same self-match applies.
            if runner and ("pkill" in t or "pgrep" in t) and " " in t:
                found.extend(self_matching_pkills(t))
            i += 1
            continue
        full, pattern, j = False, None, i + 1
        while j < len(tokens) and tokens[j] not in SEPARATORS:
            t = tokens[j]
            if t == "--full":
                full = True
            elif t.startswith("--"):
                pass
            elif t.startswith("-") and len(t) > 1 and not t[1:].isdigit():
                letters = t[1:]
                full = full or "f" in letters
                # Options that take a value: -g -G -P -s -t -u -U -d -F (and their attached forms).
                if letters[-1] in "gGPstuUdF" and len(letters) == 1:
                    j += 1
            elif pattern is None and not (t.startswith("-") and t[1:].isdigit()):
                pattern = t
            j += 1
        if full and pattern and "[" not in pattern:
            found.append(pattern)
        i = j
        starts_command = True
    return found


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        command = (d.get("tool_input") or {}).get("command") or ""
        if not re.search(r"\b(pkill|pgrep)\b", command):
            return
        hits = self_matching_pkills(command)
    except Exception:
        return
    if hits:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "pkill/pgrep -f %r would also match the shell running this command (its command "
                "line holds the same text): pkill kills that shell and pgrep always reports "
                "\"found\". Stop or check a background job by the PID saved when it started "
                "(`cmd & echo $! > pidfile`, then `kill $(cat pidfile)` or `kill -0 $(cat "
                "pidfile)`), or put a bracket in the pattern so it cannot match itself: "
                "pkill -f '[%s]%s'."
                % (hits[0], hits[0][:1], hits[0][1:])),
        }}, sys.stdout)


if __name__ == "__main__":
    main()
