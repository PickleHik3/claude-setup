#!/usr/bin/env python3
"""PreToolUse hook on Agent: deny a code review of a worktree whose tests are running or red.

A review of a branch with failing tests spends its round on what the test run was about to say. The
worktree is the first one the brief names. Denied: a `code-reviewer` start while a test run holds or waits
for that worktree (the lock `gradle-slot` keeps in its git directory), or while a test class is red there
(`gradle-slot.red`, kept by bin/gradle-red). A class the brief names is let through: the reviewer then
knows of it. So is one whose file is gone. Every other agent is allowed, and it fails open: a brief without
a worktree, or files it cannot read, are allowed.
"""
import fcntl
import json
import os
import re
import subprocess
import sys

PATH = re.compile(r"(?:~|\.{1,2})?/[^\s`'\"<>()\[\]{},;:*|]+|\.\./[^\s`'\"<>()\[\]{},;:*|]+")
TEST_RUN = re.compile(r"\btest(?:[A-Za-z0-9_]*UnitTest)?\b")
MAX_NAMED = 12


def git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, timeout=5)
    return r.stdout.strip() if r.returncode == 0 else ""


def worktree(prompt, cwd):
    """(top, git directory) of the first linked worktree the brief names, else of the first checkout."""
    first = None
    for word in PATH.findall(prompt):
        path = os.path.normpath(os.path.join(cwd, os.path.expanduser(word.rstrip("."))))
        if not os.path.isdir(path):
            continue
        top = git(path, "rev-parse", "--show-toplevel")
        own = top and git(path, "rev-parse", "--absolute-git-dir")
        if not own:
            continue
        if os.path.basename(os.path.dirname(own)) == "worktrees":
            return top, own
        first = first or (top, own)
    return first


def running(own):
    """What the test run in this checkout is, or None."""
    lock = os.path.join(own, "gradle-slot.lock")
    if not os.path.exists(lock):
        return None
    with open(lock, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return None
        except BlockingIOError:
            pass
    with open(os.path.join(own, "gradle-slot.owner")) as f:
        said = f.read().strip()
    # "<label> <tasks>, since HH:MM": the label is the folder's name and may hold the word test.
    return said if TEST_RUN.search(said.split(" ", 1)[-1]) else None


def red(top, own, prompt):
    path = os.path.join(own, "gradle-slot.red")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        classes = f.read().split()
    out = []
    for cls in classes:
        name = cls.split("$")[0].rsplit(".", 1)[-1]
        if cls == "build":
            out.append("the build of the tests")
        elif re.search(r"\b%s\b" % re.escape(name), prompt):
            continue
        elif git(top, "ls-files", "-co", "--exclude-standard", "--", "*/%s.java" % name, "*/%s.kt" % name,
                 "%s.java" % name, "%s.kt" % name) and name not in out:
            out.append(name)
    return out


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))


def main():
    try:
        d = json.load(sys.stdin)
        call = d.get("tool_input") or {}
        if d.get("tool_name") not in ("Agent", "Task") or call.get("subagent_type") != "code-reviewer":
            return
        prompt = call.get("prompt") or ""
        found = worktree(prompt, d.get("cwd") or os.getcwd())
        if not found:
            return
        top, own = found
        said = running(own)
        if said:
            deny("The tests of %s are still running (%s). Start the review when they have passed: what they "
                 "find is a round the reviewer need not spend." % (top, said))
            return
        failed = red(top, own, prompt)
        if failed:
            more = len(failed) - MAX_NAMED
            deny("Red in %s since their last run: %s%s. Fix them, or run them again if the failure was not "
                 "theirs, and start the review when they have passed. One that is red on the base too: name its "
                 "class in the brief, with that." % (top, ", ".join(failed[:MAX_NAMED]),
                                                     " and %d more" % more if more > 0 else ""))
    except Exception:
        return


if __name__ == "__main__":
    main()
