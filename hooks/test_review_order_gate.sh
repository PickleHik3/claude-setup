#!/usr/bin/env bash
# review-order-gate cases: empty stdout = allow, "deny" in stdout = deny.
cd "$(dirname "$0")" || exit 1
HOOK="$PWD/review-order-gate.py"
T=$(mktemp -d); trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$T"' EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
R="$T/repo"; git init -q -b main "$R"; mkdir -p "$R/src/a"
touch "$R/src/a/OneTest.java" "$R/src/a/RowTest.kt"; git -C "$R" add .; git -C "$R" commit -q -m base
git -C "$R" worktree add -q -b x "$T/wt-test-x"; git -C "$R" worktree add -q -b y "$T/wt-y"
X=$(git -C "$T/wt-test-x" rev-parse --absolute-git-dir)
fail=0
check() {  # name expected prompt [agent]
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Agent","cwd":sys.argv[3],"tool_input":{"subagent_type":sys.argv[2],"prompt":sys.argv[1]}}))' "$3" "${4:-code-reviewer}" "$R")
  out=$(printf '%s' "$json" | python3 "$HOOK")
  got=allow; [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got: $out"; fail=1; fi
}
B="Worktree: $T/wt-test-x. Base: main."
check "nothing known" allow "$B"
printf 'a.OneTest\n' > "$X/gradle-slot.red"
check "a red class" deny "$B"
check "a relative path" deny 'Review `../wt-test-x`, base main'
check "a path inside it, after one that is no checkout" deny "Report: $T/r.md, see $T/wt-test-x/src"
check "another agent" allow "$B" Explore
check "another worktree first" allow "Worktree: $T/wt-y. Compare with $T/wt-test-x"
check "the main checkout named first, then the worktree" deny "Repo $R, worktree $T/wt-test-x"
check "the brief names it" allow "$B OneTest is red on main too."
check "a longer name is another class" deny "$B See AOneTestHelper."
printf 'a.GoneTest\n' > "$X/gradle-slot.red"; check "a class whose file is gone" allow "$B"
printf 'a.RowTest$Inner\n' > "$X/gradle-slot.red"; check "a nested class, in Kotlin" deny "$B"
printf 'build\n' > "$X/gradle-slot.red"; check "tests that did not compile" deny "$B"
rm "$X/gradle-slot.red"
hold() { flock "$X/gradle-slot.lock" sleep 30 & sleep 0.3; }
echo "wt-test-x :app:testDebugUnitTest (tests:4), since 10:00" > "$X/gradle-slot.owner"
touch "$X/gradle-slot.lock"; check "a test run that ended" allow "$B"
hold; check "a test run going on" deny "$B"
echo "wt-test-x :app:assembleDebug, since 10:00" > "$X/gradle-slot.owner"
check "an app build going on, in a folder with test in its name" allow "$B"
check "no worktree named" allow "Review the last commit"
[[ -z $(echo nonsense | python3 "$HOOK") ]] && echo "ok   malformed input -> allow" || { echo "FAIL malformed input"; fail=1; }
exit $fail
