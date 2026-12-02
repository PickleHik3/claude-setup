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
TARGETS = ("pkill", "pgrep")
# Options that take a value: short letters, and long names (also given as --name=value).
SHORT_VALUE = "gGPstuUdF"
LONG_VALUE = {"--delimiter", "--euid", "--uid", "--pgroup", "--group", "--parent", "--session",
              "--terminal", "--ns", "--nslist", "--pidfile", "--signal"}


HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(?:'([^']*)'|\"([^\"]*)\"|([A-Za-z_][A-Za-z0-9_]*))")


def strip_heredocs(command):
    """Drop heredoc bodies (and their terminator lines): they are data, not commands."""
    out, pending = [], []  # pending: (terminator, tabs allowed) of heredocs opened on a line
    for line in command.split("\n"):
        if pending:
            word, dash = pending[0]
            if (line.lstrip("\t") if dash else line) == word:
                pending.pop(0)
            continue
        out.append(line)
        for m in HEREDOC.finditer(line):
            before = line[:m.start()]
            if before.count("'") % 2 or before.count('"') % 2:
                continue  # inside quotes
            pending.append((m.group(2) or m.group(3) or m.group(4), m.group(1) == "-"))
    return "\n".join(out)


def strip_comments(command):
    """Drop shell comments: a `#` that starts a word outside quotes runs to the end of its line."""
    out, quote, prev, i = [], None, "\n", 0
    while i < len(command):
        c = command[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(command):
                out.append(c)
                i += 1
                c = command[i]
            elif c == quote:
                quote = None
        elif c == "\\" and i + 1 < len(command):
            out.append(c)
            i += 1
            c = command[i]
        elif c in "'\"":
            quote = c
        elif c == "#" and (prev.isspace() or prev in ";&|()"):
            while i < len(command) and command[i] != "\n":
                i += 1
            continue
        out.append(c)
        prev = c
        i += 1
    return "".join(out)


def tokenize(command):
    """Raw tokens: quotes are kept, so a quoted `;` is not mistaken for a separator."""
    lex = shlex.shlex(strip_comments(strip_heredocs(command)).replace("\n", " ; "), posix=False, punctuation_chars=";&|()")
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def unquote(t):
    if len(t) >= 2 and t[0] in "'\"" and t[-1] == t[0]:
        return t[1:-1]
    return t


def self_matching(command):
    """(executable, pattern) of `pkill -f` / `pgrep -f` calls in command that match their own shell."""
    tokens = tokenize(command)
    found = []
    i = 0
    starts_command, runner = True, False
    while i < len(tokens):
        t = tokens[i]
        if t in SEPARATORS:
            starts_command, runner = True, False
            i += 1
            continue
        word = unquote(t)
        base = word.rsplit("/", 1)[-1]
        if starts_command:
            runner = base in RUNNERS
            starts_command = False
        if base not in TARGETS:
            # A command handed to another shell as one string (ssh host '...', bash -c '...')
            # runs there as `sh -c '<string>'`, so the same self-match applies.
            if runner and ("pkill" in word or "pgrep" in word) and " " in word:
                found.extend(self_matching(word))
            i += 1
            continue
        full, pattern, j = False, None, i + 1
        while j < len(tokens) and tokens[j] not in SEPARATORS:
            t = unquote(tokens[j])
            if t == "--full":
                full = True
            elif t.startswith("--"):
                if t in LONG_VALUE:
                    j += 1
            elif t.startswith("-") and len(t) > 1 and not t[1:].isdigit():
                letters = t[1:]
                for k, ch in enumerate(letters):
                    if ch in SHORT_VALUE:
                        if k == len(letters) - 1:
                            j += 1  # the value is the next word
                        break
                    if ch == "f":
                        full = True
            elif pattern is None:
                pattern = t
            j += 1
        if full and pattern and "[" not in pattern:
            found.append((base, pattern))
        i = j
        starts_command = True
    return found


def reason(exe, pattern):
    bracket = "%s -f '[%s]%s'" % (exe, pattern[:1], pattern[1:])
    if exe == "pgrep":
        return ("pgrep -f %r would also match the shell running this command (its command line "
                "holds the same text), so it always reports \"found\". Check a background job "
                "by the PID saved when it started (`cmd & echo $! > pidfile`, then `kill -0 "
                "$(cat pidfile)`), or put a bracket in the pattern so it cannot match itself: "
                "%s." % (pattern, bracket))
    return ("pkill -f %r would also match the shell running this command (its command line "
            "holds the same text) and kill it. Stop a background job by the PID saved when "
            "it started (`cmd & echo $! > pidfile`, then `kill $(cat pidfile)`), or put a "
            "bracket in the pattern so it cannot match itself: %s." % (pattern, bracket))


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        command = (d.get("tool_input") or {}).get("command") or ""
        if not re.search(r"\b(pkill|pgrep)\b", command):
            return
        hits = self_matching(command)
    except Exception:
        return
    if hits:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason(*hits[0]),
        }}, sys.stdout)


if __name__ == "__main__":
    main()
