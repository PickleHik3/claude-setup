#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny a polling loop on a process or a log, and a long foreground sleep.

Denied: an `until` or `while` loop that uses `pgrep` in its condition or body, or one that polls
with `grep -q` together with `sleep`. `pgrep -f` matches the loop's own `bash -c` command line, so
such a loop never ends, and any such loop outlives the job it waits for and blocks the shell.
Allowed: a single `pgrep` outside a loop, `while read` loops over input, `for` loops, `grep -q`
without a loop. A string handed to another shell (`ssh host '...'`, `bash -c '...'`) is checked
the same way, and inside an open loop it counts for that loop. Assignments and wrappers
(`VAR=x`, `env`, `nice`, `timeout N`, ...) before a command are skipped. Fails open: a command it
cannot read is allowed.

Also denied: a single `sleep` over LONGEST_SLEEP seconds in a call that does not set
`run_in_background`. The session can do nothing else until it ends, answering the user included.
Allowed: shorter sleeps, however many, one the shell itself puts in the background (`sleep 90 &`),
and one whose length is not a plain number.
"""
import json
import re
import shlex
import sys

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n", ";;", ";&"}
# Commands whose string argument is run by another shell.
RUNNERS = {"ssh", "bash", "sh", "zsh", "dash", "su", "adb", "runas"}
# Words after which the next word is a command.
LEADERS = {"until", "while", "do", "then", "else", "elif", "if", "!", "{", "time"}
# Commands that run the next command; their options and values are skipped.
WRAPPERS = {"env", "command", "nice", "timeout", "stdbuf", "nohup", "exec", "sudo", "ionice",
            "setsid"}
WRAPPER_VALUE_OPTS = {"-s", "-k", "-u", "-g", "-C", "-n", "-c", "-p", "-i", "-o", "-e"}
GREPS = {"grep", "egrep", "fgrep", "rg"}
# grep options that take a value: short letters and long names (also given as --name=value).
GREP_SHORT_VALUE = "efmABCdD"
GREP_LONG_VALUE = {"--regexp", "--file", "--max-count", "--context", "--after-context",
                   "--before-context", "--label", "--include", "--exclude", "--exclude-from",
                   "--exclude-dir", "--directories", "--devices", "--binary-files"}
LONGEST_SLEEP = 60
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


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


def has_wait_loop(command, outer=()):
    """True when command holds an until/while loop that polls with pgrep, or grep -q plus sleep.
    outer: the loop entries already open around this command (a string run by a runner)."""
    tokens = tokenize(command)
    stack = list(outer)  # one [kind, saw_grep_q, saw_sleep] per open loop
    starts, runner, wrapping = True, False, False
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in SEPARATORS:
            starts, runner, wrapping = True, False, False
            i += 1
            continue
        word = unquote(t)
        base = word.rsplit("/", 1)[-1]
        polling = [e for e in stack if e[0] in ("until", "while")]
        if not starts:
            if runner and " " in word and has_wait_loop(word, polling):
                return True
            i += 1
            continue
        if wrapping and (word.startswith("-") or ASSIGN.match(word)
                         or re.fullmatch(r"\d+(\.\d+)?[smhd]?", word)):
            i += 2 if word in WRAPPER_VALUE_OPTS else 1
            continue
        if ASSIGN.match(word):
            i += 1
            continue  # VAR=x cmd: the next word is the command
        if base in LEADERS:
            if base in ("until", "while"):
                stack.append([base, False, False])
            i += 1
            continue  # the next word is still a command
        if base in WRAPPERS:
            wrapping = True
            i += 1
            continue
        starts = wrapping = False
        runner = base in RUNNERS
        if base in ("for", "select"):
            stack.append([base, False, False])
        elif base == "done":
            if len(stack) > len(outer):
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
                a = unquote(tokens[j])
                if a == "--":
                    break
                quiet = a in ("--quiet", "--silent")
                if a in GREP_LONG_VALUE:
                    j += 1
                elif re.match(r"-[A-Za-z][A-Za-z0-9]*$", a):
                    for k, ch in enumerate(a[1:]):
                        if ch == "q":
                            quiet = True
                        if ch in GREP_SHORT_VALUE:
                            if k == len(a) - 2:
                                j += 1  # the value is the next word
                            break
                if quiet:
                    for e in polling:
                        e[1] = True
                j += 1
        i += 1
    # An unterminated loop (cut-off command) is judged on what it holds so far.
    return any(k in ("until", "while") and g and s for k, g, s in stack[len(outer):])


def longest_sleep(command):
    """Seconds of the longest `sleep` the command waits for, 0 when there is none."""
    tokens = tokenize(command)
    longest = 0
    starts, runner, wrapping = True, False, False
    i = 0
    while i < len(tokens):
        word = unquote(tokens[i])
        base = word.rsplit("/", 1)[-1]
        i += 1
        if tokens[i - 1] in SEPARATORS:
            starts, runner, wrapping = True, False, False
        elif not starts:
            if runner and " " in word:
                longest = max(longest, longest_sleep(word))
        elif base == "sleep":
            starts = False
            total = 0
            while i < len(tokens) and tokens[i] not in SEPARATORS:
                m = re.fullmatch(r"(\d+(?:\.\d+)?|\.\d+)([smhd]?)", unquote(tokens[i]))
                if m:
                    total += float(m.group(1)) * UNITS[m.group(2)]
                i += 1
            if i == len(tokens) or tokens[i] != "&":
                longest = max(longest, total)
        elif base in WRAPPERS:
            wrapping = True
        elif wrapping and word in WRAPPER_VALUE_OPTS:
            i += 1
        elif not (ASSIGN.match(word) or base in LEADERS or wrapping
                  and (word.startswith("-") or re.fullmatch(r"\d+(\.\d+)?[smhd]?", word))):
            starts = False
            runner = base in RUNNERS
    return longest


def deny(reason):
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, sys.stdout)


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        tool_input = d.get("tool_input") or {}
        command = tool_input.get("command") or ""
        loop = bool(re.search(r"\b(until|while)\b", command)) and has_wait_loop(command)
        slept = 0
        if "sleep" in command and not tool_input.get("run_in_background"):
            slept = longest_sleep(command)
    except Exception:
        return
    if loop:
        deny("A polling loop on a process or a log (until/while with pgrep, or grep -q with "
             "sleep) outlives the job it waits for and blocks the shell; `pgrep -f` also "
             "matches the loop's own command line, so it never ends. Instead run the job with "
             "`run_in_background` and wait for its completion notice, or run it in the "
             "foreground with `timeout: 600000` (10 minutes, the Bash tool's maximum).")
    elif slept > LONGEST_SLEEP:
        deny("A foreground `sleep` over %d seconds blocks the session, and the user's messages "
             "wait with it. Start the job you are waiting for with `run_in_background`: its "
             "completion notice brings you back, so work on something else or end the turn. For "
             "something that gives no notice, put the wait in the background too: this same "
             "command with `run_in_background`." % LONGEST_SLEEP)


if __name__ == "__main__":
    main()
