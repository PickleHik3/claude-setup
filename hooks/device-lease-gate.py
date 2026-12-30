#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny raw `adb` to a device another session holds the lease on.

`ad` (android/skills/android-control) gives one driver at a time to a device through a lease file
per device under ~/.local/state/ad/leases, and refuses its own changing commands without it. A raw
`adb -s SERIAL ...` goes round that: a chained command once read a phone seconds after its lease
request had been refused. This hook closes the gap for the case that matters, a lease someone else
holds now, for a phone whose user has it back (`ad -s NAME word busy`) and for an emulator they banned
(`ad -s NAME ban`), which both stop every session, the lease holder too. Any other device nobody has leased is not gated: take a lease first all the same.

Denied: a command word that is `adb` by basename, with `-s SERIAL` (or after `ANDROID_SERIAL=SERIAL`),
anywhere in a chain or in a string handed to a local shell (`bash -c '...'`), when a live lease on
that device belongs to another owner. The device of a lease is its `serial=` line (written by `ad`
for emulator slots and named targets) or, for a lease taken on a bare serial, its file name.
Allowed: everything else, including `adb` with no serial, `adb` inside `ssh host '...'` (it runs on
that host), and any command while the lease is yours or lapsed. The owner is $AD_OWNER, else
$CLAUDE_CODE_SESSION_ID, else the hook input's session_id: the same value `ad` uses.
Fails open: a command or a lease file it cannot read is allowed.
"""
import json
import os
import re
import shlex
import sys
import time

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n", ";;", ";&"}
LOCAL_SHELLS = {"bash", "sh", "zsh", "dash"}
# adb's global options that take a value, so the value is not read as the subcommand.
ADB_VALUE_OPTS = {"-H", "-P", "-L", "-t"}
ASSIGN = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.S)


def split(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    lexer.whitespace = " \t\r"
    tokens = []
    for token in lexer:
        # A newline ends a command like `;` does.
        parts = token.split("\n")
        for i, part in enumerate(parts):
            if i:
                tokens.append("\n")
            if part:
                tokens.append(part)
    return tokens


def serials(command, depth=0):
    """The serials every `adb` command word in `command` is aimed at."""
    found = []
    if depth > 3:
        return found
    tokens = split(command)
    start = True          # the next token is a command word (or an assignment before it)
    env_serial = None
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in SEPARATORS:
            start, env_serial = True, None
            i += 1
            continue
        if start:
            assign = ASSIGN.fullmatch(token)
            if assign:
                if assign.group(1) == "ANDROID_SERIAL":
                    env_serial = assign.group(2)
                i += 1
                continue
            start = False
            name = os.path.basename(token)
            if name == "adb":
                serial = env_serial
                j = i + 1
                while j < len(tokens) and tokens[j] not in SEPARATORS:
                    if tokens[j] == "-s" and j + 1 < len(tokens):
                        serial = tokens[j + 1]
                        break
                    if not tokens[j].startswith("-"):
                        break    # the subcommand: adb's own options are over
                    j += 2 if tokens[j] in ADB_VALUE_OPTS else 1
                if serial:
                    found.append(serial)
            elif name in LOCAL_SHELLS:
                j = i + 1
                while j < len(tokens) and tokens[j] not in SEPARATORS:
                    if tokens[j] == "-c" and j + 1 < len(tokens):
                        found.extend(serials(tokens[j + 1], depth + 1))
                        break
                    j += 1
        i += 1
    return found


def leases(directory):
    """Each lease file as (key, fields)."""
    try:
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        if name.endswith((".tmp", ".lock")):
            continue
        try:
            with open(os.path.join(directory, name)) as f:
                fields = dict(line.rstrip("\n").split("=", 1) for line in f if "=" in line)
        except (OSError, ValueError):
            continue
        yield name, fields


def sanitized(serial):
    """A serial as `ad` names its lease file (lease_key)."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", serial)


def busy_word(serial, directory):
    """What the user said, when `ad` recorded that they have the phone at `serial` back; else None."""
    try:
        names = [name for name in os.listdir(directory) if name.startswith(".word.") and not name.endswith(".tmp")]
    except OSError:
        return None
    for name in names:
        try:
            with open(os.path.join(directory, name)) as f:
                lines = f.read().splitlines()
        except (OSError, ValueError):
            continue
        if "word=busy" in lines and "serial=" + serial in lines:
            return next((line[5:] for line in lines if line.startswith("said=")), "")
    return None


def banned(serial, directory):
    """The id of the emulator at `serial` when `ad` recorded that the user banned it; else None."""
    try:
        names = [name for name in os.listdir(directory) if name.startswith(".ban.") and not name.endswith(".tmp")]
    except OSError:
        return None
    for name in names:
        try:
            with open(os.path.join(directory, name)) as f:
                if "serial=" + serial in f.read().splitlines():
                    return name[len(".ban."):]
        except (OSError, ValueError):
            continue
    return None


def held_by_another(serial, owner, directory, now):
    """(key, fields) of a live lease on `serial` that is not `owner`'s, or None."""
    for key, fields in leases(directory):
        try:
            live = int(fields.get("expires", "0")) > now
        except ValueError:
            continue
        if not live or fields.get("owner") == owner:
            continue
        if fields.get("serial") == serial or key == sanitized(serial) or key == serial:
            return key, fields
    return None


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        command = (d.get("tool_input") or {}).get("command") or ""
        if "adb" not in command:
            return
        owner = os.environ.get("AD_OWNER") or os.environ.get("CLAUDE_CODE_SESSION_ID") or d.get("session_id") or ""
        directory = os.environ.get("AD_LEASES") or os.path.expanduser("~/.local/state/ad/leases")
        now = int(time.time())
        hit = said = ban = None
        for serial in serials(command):
            ban = banned(serial, directory)
            if ban is not None:
                break
            said = busy_word(serial, directory)
            if said is not None:
                break
            held = held_by_another(serial, owner, directory, now)
            if held:
                hit = (serial,) + held
                break
    except Exception:
        return
    if ban is not None:
        deny("The user banned the emulator %s (%s) for agents, so this adb command was not run, reads included. "
             "Take another device (`ad devices`), or ask; only the user lifts it." % (ban, serial))
    elif said is not None:
        deny('The user has the phone at %s back ("%s"), so this adb command was not run, reads included. '
             "Leave it and ask; `ad` still reads logs (logcat, crash, top)." % (serial, said))
    elif hit:
        serial, key, fields = hit
        key = fields.get("name") or key
        minutes = max(1, (int(fields.get("expires", "0")) - now + 59) // 60)
        deny("Another session holds the lease on %s (%s; up to %d min left), so this adb command to %s "
             "was not run, reads included. Wait for the device (`ad -s %s lease acquire --wait \"purpose\"`) "
             "and drive it through `ad`; if the lease was refused, stop and say so."
             % (key, fields.get("purpose") or "no purpose given", minutes, serial, key))


def deny(reason):
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, sys.stdout)


if __name__ == "__main__":
    main()
