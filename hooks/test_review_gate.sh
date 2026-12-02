#!/usr/bin/env bash
# review-gate cases: empty stdout = allow, "deny" in stdout = deny.
cd "$(dirname "$0")" || exit 1
HOOK="$PWD/review-gate.py"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export CX_STATE="$T/state"; mkdir -p "$CX_STATE/stamps"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
R="$T/repo"; git init -q -b main "$R"
git -C "$R" commit -q --allow-empty -m base
git -C "$R" branch worktree-agent-x
git -C "$R" commit -q --allow-empty -m w1; git -C "$R" branch feature
git -C "$R" worktree add -q -b other-name "$R/.claude/worktrees/wt1" main
git -C "$R/.claude/worktrees/wt1" commit -q --allow-empty -m w2
git -C "$R" worktree add -q -b worktree-agent-y "$T/wt-y" main
git -C "$T/wt-y" commit -q --allow-empty -m y1
SHA_X=$(git -C "$R" rev-parse worktree-agent-x)
SHA_Y=$(git -C "$R" rev-parse worktree-agent-y)
fail=0
check() {  # name expected command [cwd]
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","cwd":sys.argv[2],"tool_input":{"command":sys.argv[1]}}))' "$3" "${4:-$R}")
  out=$(printf '%s' "$json" | python3 "$HOOK")
  got=allow; [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got"; fail=1; fi
}
check "worker merge, no stamp" deny 'git merge worktree-agent-y'
check "worker merge with flags, no stamp" deny 'git merge --no-ff -m "x" worktree-agent-y'
check "worktree under .claude/worktrees, other name" deny 'git merge other-name'
check "git -C path merge" deny "git -C $R merge worktree-agent-y" "$T"
check "merge-gated.sh" deny 'scripts/merge-gated.sh worktree-agent-y'
check "in a chain" deny 'cd x; git status && git merge worktree-agent-y'
check "ordinary branch" allow 'git merge feature'
check "origin/main" allow 'git merge origin/main'
check "merge --abort" allow 'git merge --abort'
check "merge --continue" allow 'git merge --continue'
check "unresolvable other ref fails open" allow 'git merge some-branch-nope'
check "unresolvable worker ref fails closed" deny 'git merge worktree-agent-nope'
check "newline then another command" deny $'git merge worktree-agent-y\ngit status'
check "trailing comment" deny 'git merge worktree-agent-y # note'
check "several refs, second is a worker" deny 'git merge feature worktree-agent-y'
check "cd earlier in the line" deny "cd $R && git merge worktree-agent-y" "$T"
check "cd to a dir where the ref does not exist" deny "cd $T && git merge worktree-agent-y" "$T"
check "no merge" allow 'git log --oneline'
echo '{"kind":"review"}' > "$CX_STATE/stamps/$SHA_Y"
check "review stamp without verdict" deny 'git merge worktree-agent-y'
echo '{"kind":"review","verdict":"fix-first"}' > "$CX_STATE/stamps/$SHA_Y"
check "review said fix-first" deny 'git merge worktree-agent-y'
echo '{"kind":"review","verdict":"reject"}' > "$CX_STATE/stamps/$SHA_Y"
check "review said reject" deny 'git merge worktree-agent-y'
echo 'garbage' > "$CX_STATE/stamps/$SHA_Y"
check "malformed stamp" deny 'git merge worktree-agent-y'
echo '{"kind":"skip","reason":"docs"}' > "$CX_STATE/stamps/$SHA_Y"
check "skip stamp" allow 'git merge worktree-agent-y'
echo '{"kind":"review","verdict":"merge"}' > "$CX_STATE/stamps/$SHA_Y"
check "stamp for head" allow 'git merge worktree-agent-y'
check "merge-gated.sh with stamp" allow 'scripts/merge-gated.sh worktree-agent-y'
git -C "$T/wt-y" commit -q --allow-empty -m y2
check "stamp for an older sha" deny 'git merge worktree-agent-y'
out=$(printf 'not json' | python3 "$HOOK")
[[ -z $out ]] && echo "ok   malformed input fails open -> allow" || { echo "FAIL malformed input"; fail=1; }
out=$(printf '%s' '{"tool_name":"Read","tool_input":{"file_path":"/x"}}' | python3 "$HOOK")
[[ -z $out ]] && echo "ok   non-Bash tool -> allow" || { echo "FAIL non-Bash tool"; fail=1; }
out=$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"git merge '"'"'unterminated"}}' | python3 "$HOOK")
[[ -z $out ]] && echo "ok   unparsable command fails open -> allow" || { echo "FAIL unparsable"; fail=1; }
exit $fail
