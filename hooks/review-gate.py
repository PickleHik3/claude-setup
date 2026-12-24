#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny a merge into the main working branch that has no review stamp.

A repo names its main working branch with `git config claude.mainBranch <name>` (v2-redesign,
dev). A merge run while that branch is checked out is gated, except for the branch itself, its
remote copy, a ref already contained in HEAD, and long-lived branches listed with `git config
--add claude.noReviewBranch <name>`. In a repo that names no main branch, branches named
`worktree-agent-*` or checked out under a `.claude/worktrees/` directory are gated wherever they
merge. `git merge <ref>`, `git -C <path> merge <ref>` and `scripts/merge-gated.sh <ref>` are read:
the head sha of <ref> must have a stamp file in `$CX_STATE/stamps/` (default
~/.local/state/cx/stamps/), written by `cx stamp` (the code-reviewer agent runs it), `cx review`
or `cx asset`. A stamp for an older commit does not count. Policy, but it fails open: a command it
cannot read, or a ref git cannot resolve, is allowed.
"""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}


def git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, timeout=5)
    return r.stdout.strip() if r.returncode == 0 else ""


def merge_targets(command, cwd):
    """(directory, ref) for every ref of every merge in command; `cd` and `git -C` set the directory."""
    found = []
    here = cwd
    for line in command.splitlines():
        lex = shlex.shlex(line, posix=True, punctuation_chars=";&|()")
        lex.whitespace_split = True
        lex.commenters = "#"
        try:
            tokens = list(lex)
        except ValueError:
            continue  # cannot read this line: fail open
        i = 0
        while i < len(tokens):
            base = tokens[i].rsplit("/", 1)[-1]
            j = i + 1
            if base == "cd" and j < len(tokens) and tokens[j] not in SEPARATORS:
                here = os.path.join(here, os.path.expanduser(tokens[j]))
            elif base == "git":
                where = here
                while j < len(tokens) and tokens[j] not in SEPARATORS and tokens[j].startswith("-"):
                    if tokens[j] in ("-C", "-c", "--git-dir", "--work-tree") and j + 1 < len(tokens):
                        if tokens[j] == "-C":
                            where = os.path.join(where, os.path.expanduser(tokens[j + 1]))
                        j += 1
                    j += 1
                if j < len(tokens) and tokens[j] == "merge":
                    k = j + 1
                    while k < len(tokens) and tokens[k] not in SEPARATORS:
                        if tokens[k] in ("-m", "-F", "-s", "-X", "--into-name"):
                            k += 1  # takes a value
                        elif not tokens[k].startswith("-"):
                            found.append((where, tokens[k]))
                        k += 1
            elif base == "merge-gated.sh":
                for u in tokens[j:]:
                    if u in SEPARATORS:
                        break
                    if not u.startswith("-"):
                        found.append((here, u))
            i += 1
    return found


def is_gated(cwd, ref):
    main = git(cwd, "config", "--get", "claude.mainBranch")
    if main:
        if git(cwd, "rev-parse", "--abbrev-ref", "HEAD") != main:
            return False
        free = {main} | set(git(cwd, "config", "--get-all", "claude.noReviewBranch").split())
        name = ref
        for remote in git(cwd, "remote").split():
            if ref.startswith(remote + "/"):
                name = ref[len(remote) + 1:]
        if ref in free or name in free:
            return False
        sha = git(cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if sha and subprocess.run(["git", "-C", cwd, "merge-base", "--is-ancestor", sha, "HEAD"],
                                  capture_output=True, timeout=5).returncode == 0:
            return False  # nothing new to merge
        return True
    if ref.startswith("worktree-agent-"):
        return True
    for line in git(cwd, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line.startswith("branch ") and line[7:].rsplit("refs/heads/", 1)[-1] == ref:
            return "/.claude/worktrees/" in path
    return False


def stamp_problem(path):
    """None when the stamp file lets the merge through, else why not."""
    try:
        rec = json.loads(path.read_text())
    except (OSError, ValueError):
        return "its stamp file is unreadable"
    kind = rec.get("kind") if isinstance(rec, dict) else None
    if kind in ("skip", "asset", "small"):
        return None
    if kind == "review":
        v = rec.get("verdict")
        if v == "merge":
            return None
        if v in ("fix-first", "reject"):
            return "review said %s: fix the findings, commit, then review the new head" % v
    return "its stamp has no usable verdict (kind %r)" % kind


def deny(reason):
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": reason}}, sys.stdout)


def main():
    try:
        d = json.load(sys.stdin)
        if d.get("tool_name") != "Bash":
            return
        command = (d.get("tool_input") or {}).get("command") or ""
        if "merge" not in command:
            return
        cwd = d.get("cwd") or os.getcwd()
        targets = merge_targets(command, cwd)
        stamps = Path(os.environ.get("CX_STATE") or "~/.local/state/cx").expanduser() / "stamps"
        for where, ref in targets:
            if not is_gated(where, ref):
                continue
            sha = git(where, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
            if not sha:
                if ref.startswith("worktree-agent-"):
                    deny("cannot resolve %s from %s; run the merge from the repo" % (ref, where))
                    return
                continue
            current = git(where, "rev-parse", "--abbrev-ref", "HEAD") or "<current branch>"
            stamp = stamps / sha
            problem = "it has no review stamp" if not stamp.is_file() else stamp_problem(stamp)
            if problem is None:
                continue
            deny("%s (head %s) cannot be merged into %s: %s. Follow the pre-merge-review "
                 "skill: spawn the code-reviewer agent on it with base %s, which stamps its "
                 "verdict, then merge. A docs-only change or a revert: `cx stamp <worktree> "
                 "--kind skip --reason TEXT`. A small change on top of a commit reviewed as "
                 "merge: `--kind small`, which refuses what needs a new review. "
                 "Stamp and merge in separate Bash calls: the gate checks the whole command "
                 "before any of it runs."
                 % (ref, sha[:12], current, problem, current))
            return
    except Exception:
        return


if __name__ == "__main__":
    main()
