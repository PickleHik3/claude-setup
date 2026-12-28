#!/usr/bin/env bash
# agent-tidy against a throwaway HOME: what goes, what stays, and that a dry run changes nothing.
AT="${1:-$(cd "$(dirname "$0")" && pwd)/agent-tidy}"
T="$(mktemp -d)"; trap 'cd /; [ -z "${SP:-}" ] || kill $SP 2>/dev/null; rm -rf "$T"' EXIT
export HOME="$T/home" GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export AGENT_TIDY_SCRATCH="$T/home/scratch"; unset GRADLE_USER_HOME
OLD='2026-01-01T00:00:00'; export GIT_AUTHOR_DATE=$OLD GIT_COMMITTER_DATE=$OLD
R="$HOME/Projects/app"; W="$HOME/Projects"; mkdir -p "$R"; fail=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
g() { git -C "$R" "$@" >/dev/null 2>&1; }
cd "$R" || exit 1; git init -q -b trunk .; git config claude.mainBranch trunk
printf 'build/\n*.log\nlocal.properties\n' > .gitignore; git add -A; git commit -qm base; g branch pre
wt() { # <name> [commit]: a worktree on a branch of that name, with a commit merged into trunk unless "fresh"/"open"
  g worktree add "$W/$1" -b "$1" trunk
  [ "${2:-}" = fresh ] && return
  echo "$1" > "$W/$1/$1.txt"; git -C "$W/$1" add -A; git -C "$W/$1" commit -qm "$1"
  [ "${2:-}" = open ] || g merge --no-ff "$1" -m "Merge $1"
}
wt done; wt fresh fresh; wt open open; wt edited; wt report; wt stood; wt recent; wt locked
wt built; wt tried open
g worktree add "$W/pre" pre; g worktree add --detach "$W/loose" trunk
# The testing branch takes trunk in, where "fresh" stands, and a branch that trunk has not taken yet.
git -C "$W/pre" merge -q --no-ff -m "Merge trunk" trunk; git -C "$W/pre" merge -q --no-ff -m "Merge tried" tried
echo x > "$W/edited/new.txt"; echo x > "$W/report/finding.log"; mkdir -p "$W/built/app/build"; echo x > "$W/built/app/build/a"; echo x > "$W/built/local.properties"
g worktree lock "$W/locked"
for f in "$R"/.git/worktrees/*; do case $f in */recent) ;; *) touch -d "$OLD" "$f"/index "$f"/HEAD "$f"/logs/HEAD 2>/dev/null ;; esac; done
( cd "$W/stood" && exec sleep 60 ) & SP=$!; sleep 0.3
D="$HOME/scratch/111/scratchpad"; mkdir -p "$D/clone/.git" "$HOME/.claude-memory/p"
for f in old.apk named.apk new.apk old.png old.pftrace clone/.git/x.apk; do echo x > "$D/$f"; done
touch -d '3 days ago' "$D"/old.* "$D/named.apk" "$D/clone/.git/x.apk"; echo 'see named.apk' > "$HOME/.claude-memory/p/n.md"
G="$HOME/.gradle/.tmp"; mkdir -p "$G/.cache"; for f in cp-old.txt cp-new.txt .cache/kept ../gradle.properties; do echo x > "$G/$f"; done
touch -d '2 days ago' "$G/cp-old.txt" "$G/.cache/kept" "$G/../gradle.properties"
unset GIT_AUTHOR_DATE GIT_COMMITTER_DATE
state() { (cd "$HOME" && find . -printf '%p %s %T@\n' | sort; git -C "$R" for-each-ref; git -C "$R" worktree list) | sha256sum; }
a="$(state)"; out="$(bash "$AT")"; b="$(state)"
check "a dry run changes nothing" '[ "$a" = "$b" ]'
check "a dry run names the merged one" 'grep -q "^remove .*/done " <<<"$out"'
out="$(bash "$AT" --apply)"
gone() { [ ! -e "$W/$1" ] && ! git -C "$R" rev-parse -q --verify "refs/heads/$1" >/dev/null; }
check "merged, clean, old: gone with its branch" 'gone done'
check "build output and local.properties do not hold it" 'gone built'
for k in fresh open tried edited report stood recent locked pre loose; do check "$k stays" '[ -d "$W/$k" ]'; done
check "an old APK and trace go" '[ ! -e "$D/old.apk" ] && [ ! -e "$D/old.pftrace" ]'
check "a new, a named and a cloned one, and pictures stay" '[ -e "$D/new.apk" ] && [ -e "$D/named.apk" ] && [ -e "$D/old.png" ] && [ -e "$D/clone/.git/x.apk" ]'
check "a day-old file in Gradle's temp folder goes, and is counted" '[ ! -e "$G/cp-old.txt" ] && grep -q "^removed 1 files, 0 MB, from Gradle" <<<"$out"'
check "a new one, and what lies above and below, stay" '[ -e "$G/cp-new.txt" ] && [ -e "$G/.cache/kept" ] && [ -e "$G/../gradle.properties" ]'
[ $fail = 0 ] || echo "$out"
exit $fail
