#!/usr/bin/env python3
"""PreToolUse hook on Bash: send a bare `./gradlew ...` to `gradle-slot`, and deny `--stop`.

Denied: a command word that is `gradlew` by basename (`./gradlew`, `/abs/wt/gradlew`, `../gradlew`)
or `gradlew` run by a shell (`sh ./gradlew build`), anywhere in a chain, unless its only arguments
are `--version -v --help -h --status`. Also denied: `--stop` passed to gradlew or gradle-slot
(it kills every session's daemons mid-build). Also denied: a unit-test task (`test`,
`testDebugUnitTest`, `:app:testDebugUnitTest`) through gradle-slot with no `--tests` filter, unless
`FULL_SUITE=1` stands before it: a whole suite takes minutes, one class seconds. The filters may come
from the repo's picker, `$(scripts/touched-tests.sh <base>)`; any other substitution cannot be read
here and does not count. Allowed: `gradle-slot ...` and `gradlew` appearing only as an argument
(`git add gradlew`, `cat gradlew`). Heredoc bodies and comments are data;
assignments and wrappers (`VAR=x`, `env`, `nice`, `timeout N`, ...) before a command are skipped;
a string handed to another shell (`bash -c '...'`, `ssh host '...'`) is checked the same way.
When gradle-slot is not on PATH only `--stop` is denied. Fails open: a command it cannot read is
allowed.
"""
import json
import re
import shlex
import shutil
import sys

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n", ";;", ";&"}
RUNNERS = {"ssh", "bash", "sh", "zsh", "dash", "su", "adb", "runas"}
SHELLS = {"bash", "sh", "zsh", "dash"}
LEADERS = {"until", "while", "do", "then", "else", "elif", "if", "!", "{", "time"}
WRAPPERS = {"env", "command", "nice", "timeout", "stdbuf", "nohup", "exec", "sudo", "ionice",
            "setsid"}
WRAPPER_VALUE_OPTS = {"-s", "-k", "-u", "-g", "-C", "-n", "-c", "-p", "-i", "-o", "-e"}
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
CHEAP = {"--version", "-v", "--help", "-h", "--status"}

HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(?:'([^']*)'|\"([^\"]*)\"|([A-Za-z_][A-Za-z0-9_]*))")


def strip_heredocs(command):
    """Drop heredoc bodies (and their terminator lines): they are data, not commands."""
    out, pending = [], []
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
                continue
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


MASK = {" ": "\x01", "\t": "\x02", ";": "\x03", "&": "\x04", "|": "\x05", "(": "\x06", ")": "\x07",
        "\n": "\x08", ">": "\x0b", "<": "\x0c"}
UNMASK = {v: k for k, v in MASK.items()}
# Redirections (`2>&1`, `> f`, `>>f`, `&>f`, `< f`, `<<EOF`): not arguments of the command.
REDIRS = [re.compile(r"(?<![^\s;&|()])\d*[<>]+&\d+-?"),
          re.compile(r"(?<![^\s;&|()])&>>?\s*[^\s;&|()]+"),
          re.compile(r"(?<![^\s;&|()])\d*>>?\|?\s*[^\s;&|()]+"),
          re.compile(r"(?<![^\s;&|()])\d*<+\s*[^\s;&|()]+")]


def mask_quotes(command):
    """Hide spaces and operators inside quotes, so a quoted value stays one word."""
    out, quote, i = [], None, 0
    while i < len(command):
        c = command[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(command):
                out.append(c)
                i += 1
                c = command[i]
            elif c == quote:
                quote = None
            out.append(MASK.get(c, c) if c != quote and quote else c)
        else:
            if c == "\\" and i + 1 < len(command):
                out.append(c)
                i += 1
                c = command[i]
            elif c in "'\"":
                quote = c
            out.append(c)
        i += 1
    return "".join(out)


def tokenize(command):
    """Tokens with quotes kept; a quoted word with spaces or operators stays one token."""
    text = PICKER.sub("--tests=picked", strip_comments(strip_heredocs(command)))
    text = mask_quotes(text)
    for r in REDIRS:
        text = r.sub(" ", text)
    lex = shlex.shlex(text.replace("\n", " ; "), posix=False, punctuation_chars=";&|()")
    lex.whitespace_split = True
    lex.commenters = ""
    return ["".join(UNMASK.get(ch, ch) for ch in t) for t in lex]


def unquote(t):
    if len(t) >= 2 and t[0] in "'\"" and t[-1] == t[0]:
        return t[1:-1]
    return t


def base_of(word):
    return word.rsplit("/", 1)[-1]


# The repo's test picker, substituted into the command: it prints the --tests filters.
PICKER = re.compile(r"\$\([^()`]*touched-tests\.sh[^()`]*\)|`[^`]*touched-tests\.sh[^`]*`")
TEST_TASK = re.compile(r"test(\w*UnitTest)?")


def unfiltered_tests(args):
    """True when args name a unit-test task and no --tests filter (gradle-slot --run is a command)."""
    if "--run" in args or any(a == "--tests" or a.startswith("--tests=") for a in args):
        return False
    return any(not a.startswith("-") and TEST_TASK.fullmatch(a.rsplit(":", 1)[-1]) for a in args)


def scan(command, found):
    """Add "stop", "gradlew" and/or "suite" to found for each offending command in command."""
    tokens = tokenize(command)
    starts, runner, wrapping = True, False, False
    full_suite = False
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in SEPARATORS:
            starts, runner, wrapping, full_suite = True, False, False, False
            i += 1
            continue
        word = unquote(t)
        base = base_of(word)
        if not starts:
            if runner and " " in word:
                scan(word, found)
            i += 1
            continue
        if wrapping and (word.startswith("-") or ASSIGN.match(word)
                         or re.fullmatch(r"\d+(\.\d+)?[smhd]?", word)):
            i += 2 if word in WRAPPER_VALUE_OPTS else 1
            continue
        if ASSIGN.match(word):
            full_suite = full_suite or word == "FULL_SUITE=1"
            i += 1
            continue
        if base in LEADERS:
            i += 1
            continue
        if base == "command" and i + 1 < len(tokens) and unquote(tokens[i + 1]) in ("-v", "-V"):
            starts = False  # a lookup, not a run
            i += 1
            continue
        if base in WRAPPERS:
            wrapping = True
            i += 1
            continue
        starts = wrapping = False
        runner = base in RUNNERS
        # Arguments of this command, up to the next separator.
        j = i + 1
        while j < len(tokens) and tokens[j] not in SEPARATORS:
            j += 1
        args = [unquote(a) for a in tokens[i + 1:j]]
        if base in SHELLS:
            plain = [a for a in args if not a.startswith("-")]
            if plain and base_of(plain[0]) == "gradlew":
                judge(args[args.index(plain[0]) + 1:], found)
        elif base == "gradlew":
            judge(args, found)
        elif base in ("gradle-slot", "gradle") and "--stop" in args:
            found.add("stop")
        elif base == "gradle-slot" and not full_suite and unfiltered_tests(args):
            found.add("suite")
        i += 1


def judge(args, found):
    if "--stop" in args:
        found.add("stop")
    elif not args or any(a not in CHEAP for a in args):
        found.add("gradlew")


STOP_REASON = (
    "Never stop Gradle daemons (`--stop`): they are shared by every session and worktree on this "
    "machine, so stopping them kills other builds mid-flight. Daemons stay warm on purpose; the "
    "Gradle slot ledger limits concurrent builds, not daemons.")
SLOT_REASON = (
    "Build through the Gradle slot ledger: run `gradle-slot <the same args>` in the same "
    "directory instead of `./gradlew ...`; it queues behind at most N concurrent builds across "
    "all sessions. Time spent queued counts toward the Bash tool's 10-minute limit, so run long "
    "builds and suites with run_in_background. `gradle-slot --status` shows who holds the slots; "
    "do not kill a build because it looks slow, check --status first.")
SUITE_REASON = (
    "Run the tests you touched, not a whole suite: add `--tests '<class or package pattern>'` "
    "(one Robolectric class takes about 10 s; a module's suite takes minutes and holds a build slot "
    "the other sessions are waiting for), or let the repo pick them: "
    "`$(scripts/touched-tests.sh <base>)`, written in the command itself. For a whole suite on "
    "purpose, prefix the command with "
    "`FULL_SUITE=1` or use the repo's suite script (termux-launcher: `scripts/full-suite.sh`), and "
    "run it with run_in_background.")


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        command = (d.get("tool_input") or {}).get("command") or ""
        if "gradle" not in command:
            return
        found = set()
        scan(command, found)
    except Exception:
        return
    if "stop" in found:
        reason = STOP_REASON
    elif "gradlew" in found and shutil.which("gradle-slot"):
        reason = SLOT_REASON
    elif "suite" in found:
        reason = SUITE_REASON
    else:
        return
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, sys.stdout)


if __name__ == "__main__":
    main()
