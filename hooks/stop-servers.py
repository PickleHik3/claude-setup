#!/usr/bin/env python3
"""SessionEnd hook: stop the servers the session started from its scratch folder and left running.

A stand-in server is started in the background and outlives the session: it keeps its port, and one
bound to a Tailscale address stays reachable. A saved `$!` is no sure way to stop it, for in
`(cd DIR && server & echo $!)` it is the shell's, and killing that leaves the server.

A process is stopped when all of this holds: it is this user's, it carries the ended session's id in
CLAUDE_CODE_SESSION_ID, it listens on a TCP port, and it lies in Claude Code's scratch folders itself or
names them on its command line. The folder it stands in counts for a script only (INTERPRETERS): adb,
emulators, Gradle and agent-browser keep the folder of the session that happened to start them, and
other sessions use them. A server run from a project stays as well.

What it stopped goes to stderr with exit code 2, the only way a SessionEnd hook can tell the user
something; it blocks nothing. Claude Code writes "SessionEnd hook [...] failed: " before it, hence the
wording (seen on 2.1.358, 2026-12-30). Anything it cannot read, it leaves alone. Linux only: without /proc it does nothing.
"""
import json
import os
import re
import signal
import sys
import time

INTERPRETERS = re.compile(r"(python|pypy|node|bun|deno|ruby|perl|php)[0-9.]*$")


def read(path):
    with open(path, "rb") as f:
        return f.read()


def listening():
    """The port of each listening TCP socket, by inode."""
    ports = {}
    for name in ("tcp", "tcp6"):
        try:
            lines = read(f"/proc/net/{name}").decode().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            words = line.split()
            if words[3] == "0A":
                ports[words[9]] = int(words[1].rsplit(":", 1)[1], 16)
    return ports


def started(pid):
    """Its start time, which tells it from a later process with the same number; None once it is gone."""
    try:
        fields = read(f"/proc/{pid}/stat").rsplit(b")", 1)[1].split()
        return None if fields[0] == b"Z" else fields[19]
    except (OSError, IndexError):
        return None


def server(pid, session, ports):
    """(command, ports) when pid is one to stop, else None."""
    here = f"/proc/{pid}"
    if os.stat(here).st_uid != os.getuid():
        return None
    env = dict(w.split(b"=", 1) for w in read(here + "/environ").split(b"\0") if b"=" in w)
    if env.get(b"CLAUDE_CODE_SESSION_ID") != session.encode():
        return None
    scratch = os.path.join(env.get(b"CLAUDE_CODE_TMPDIR", b"/tmp").decode(), f"claude-{os.getuid()}") + "/"
    words = [w.decode("utf-8", "replace") for w in read(here + "/cmdline").split(b"\0") if w]
    program = os.readlink(here + "/exe").removesuffix(" (deleted)")
    places = words + [program]
    if INTERPRETERS.match(os.path.basename(program)):
        places.append(os.readlink(here + "/cwd") + "/")
    if not any(scratch in p for p in places):
        return None
    mine = set()
    for fd in os.listdir(here + "/fd"):
        try:
            link = os.readlink(f"{here}/fd/{fd}")
        except OSError:
            continue
        if link.startswith("socket:["):
            mine.add(ports.get(link[8:-1]))
    mine.discard(None)
    return (" ".join(os.path.basename(w) for w in words[:4]), sorted(mine)) if mine else None


def send(pid, start, what):
    if started(pid) == start:
        try:
            os.kill(pid, what)
        except OSError:
            pass


def main():
    session = json.load(sys.stdin).get("session_id")
    if not session:
        return 0
    ports, found = listening(), []
    for pid in (int(d) for d in os.listdir("/proc") if d.isdigit()):
        try:
            start, hit = started(pid), server(pid, session, ports)
        except (OSError, ValueError):
            continue
        if hit and start:
            found.append((pid, start, hit))
    for pid, start, _ in found:
        send(pid, start, signal.SIGTERM)
    end = time.monotonic() + 1
    while time.monotonic() < end and any(started(p) == s for p, s, _ in found):
        time.sleep(0.05)
    for pid, start, _ in found:
        send(pid, start, signal.SIGKILL)
    if not found:
        return 0
    names = ", ".join(f"{name} (port {', '.join(map(str, at))})" for _, _, (name, at) in found)
    print(f"no error, it stopped what this session left running: {names}", file=sys.stderr)
    return 2


try:
    code = main()
except Exception:
    code = 0
sys.exit(code)
