#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny merging a worker branch that has no review stamp.

A worker branch is one named `worktree-agent-*`, or checked out in a worktree under a
`.claude/worktrees/` directory. `git merge <ref>`, `git -C <path> merge <ref>` and
`scripts/merge-gated.sh <ref>` are gated: the head sha of <ref> must have a stamp file in
`$CX_STATE/stamps/` (default ~/.local/state/cx/stamps/), written by `cx review`, `cx asset` or
`cx stamp`. A stamp for an older commit does not count. Policy, but it fails open: a command it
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


def merge_targets(command):
    """(git -C path or None, ref) for each merge of a single ref in command."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True
    lex.commenters = ""
    tokens = list(lex)
    found, i = [], 0
    while i < len(tokens):
        t = tokens[i]
        base = t.rsplit("/", 1)[-1]
        j = i + 1
        if base == "git":
            cpath = None
            while j < len(tokens) and tokens[j] not in SEPARATORS and tokens[j].startswith("-"):
                if tokens[j] in ("-C", "-c", "--git-dir", "--work-tree") and j + 1 < len(tokens):
                    if tokens[j] == "-C":
                        cpath = tokens[j + 1]
                    j += 1
                j += 1
            if j < len(tokens) and tokens[j] == "merge":
                refs, k = [], j + 1
                while k < len(tokens) and tokens[k] not in SEPARATORS:
                    if tokens[k] in ("-m", "-F", "-s", "-X", "--into-name"):
                        k += 1  # takes a value
                    elif not tokens[k].startswith("-"):
                        refs.append(tokens[k])
                    k += 1
                if len(refs) == 1:
                    found.append((cpath, refs[0]))
        elif base == "merge-gated.sh":
            refs = []
            for u in tokens[j:]:
                if u in SEPARATORS:
                    break
                if not u.startswith("-"):
                    refs.append(u)
            if refs:
                found.append((None, refs[0]))
        i += 1
    return found


def is_worker_branch(cwd, ref):
    if ref.startswith("worktree-agent-"):
        return True
    for line in git(cwd, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line.startswith("branch ") and line[7:].rsplit("refs/heads/", 1)[-1] == ref:
            return "/.claude/worktrees/" in path
    return False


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
        targets = merge_targets(command)
        stamps = Path(os.environ.get("CX_STATE") or "~/.local/state/cx").expanduser() / "stamps"
        for cpath, ref in targets:
            where = os.path.join(cwd, cpath) if cpath else cwd
            if not is_worker_branch(where, ref):
                continue
            sha = git(where, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
            if not sha or (stamps / sha).is_file():
                continue
            current = git(where, "rev-parse", "--abbrev-ref", "HEAD") or "<current branch>"
            deny("Worker branch %s (head %s) has no review stamp. Review it first: "
                 "`cx review <worktree> --base %s` (run it in the background), then merge. "
                 "After a Codex limit, run the `code-review` skill on the branch and record it "
                 "with `cx stamp <worktree> --report FILE`. A docs-only change or a revert: "
                 "`cx stamp <worktree> --kind skip --reason TEXT`. New commits after a review "
                 "need a new review." % (ref, sha[:12], current))
            return
    except Exception:
        return


if __name__ == "__main__":
    main()
