#!/usr/bin/env bash
# apk-store and the part of gradle-slot that fills it, with a fake gradlew and small files as APKs.
# shellcheck disable=SC2034  # check reads its variables through eval
cd "$(dirname "$0")" || exit 1
AS="$PWD/apk-store" GS="$PWD/gradle-slot"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export HOME="$T/home" APK_STORE="$T/store" GRADLE_SLOTS_DIR="$T/locks" GRADLE_SLOT_POLL=0.3
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
unset APK_STORE_GB GRADLE_SLOT_HELD GRADLE_SLOTS GRADLE_SLOT_CAP GRADLE_SLOT_LOG XDG_STATE_HOME \
  WAYLAND_ABIS TERMUX_PACKAGE_VARIANT TLSTORE_LOCAL TERMUX_APK_VERSION_TAG TERMUX_SPLIT_APKS_FOR_DEBUG_BUILDS \
  JITPACK_NDK_VERSION GRADLE_USER_HOME
mkdir -p "$HOME" "$T/app-repo"
fail=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
stored() { ls -d "$APK_STORE"/app-repo/"$1"*-"${2:-debug}" 2>/dev/null; }

cd "$T/app-repo" || exit 1
git init -q -b trunk . && git config claude.mainBranch trunk
printf 'app/build/\n' > .gitignore; echo one > code
cat > gradlew <<'EOS'
#!/bin/sh
[ -n "$FAKE_EDIT" ] && echo edited >> code
for t in debug staging; do case "$*" in *ssemble[DS]*) ;; *) continue ;; esac
  d=app/build/outputs/apk/$t; mkdir -p $d
  for abi in x86_64 arm64-v8a armeabi-v7a universal; do echo "$(cat code) $t $abi" > $d/termux-app_apt-android-7-${t}_$abi.apk; done
done
exit "${FAKE_RC:-0}"
EOS
chmod +x gradlew; git add -A; git commit -qm "first"; c1="$(git rev-parse HEAD)"

"$GS" :app:testDebugUnitTest --tests X; check "a job that builds no APK stores nothing" '[ ! -e "$APK_STORE" ]'
FAKE_RC=1 "$GS" :app:assembleDebug; check "a failed build stores nothing and keeps its status" '[ $? = 1 ] && [ -z "$(stored "$c1")" ]'
"$GS" :app:assembleDebug -Pwayland=false; check "a build with other content stores nothing" '[ -z "$(stored "$c1")" ]'
WAYLAND_ABIS=x86_64 "$GS" :app:assembleDebug; check "a build for one ABI's libraries stores nothing" '[ -z "$(stored "$c1")" ]'
"$GS" :app:assembleDebug -x :app:buildWaylandHost; "$GS" :app:assembleDebug --exclude-task=lint
check "a build that leaves a task out stores nothing" '[ -z "$(stored "$c1")" ]'
"$GS" -g "$T/gh" :app:assembleDebug; GRADLE_USER_HOME="$T/gh" "$GS" :app:assembleDebug
check "a build with another Gradle home stores nothing" '[ -z "$(stored "$c1")" ]'
ORG_GRADLE_PROJECT_wayland=false "$GS" :app:assembleDebug; TERMUX_SPLIT_APKS_FOR_DEBUG_BUILDS=0 "$GS" :app:assembleDebug
check "a build changed through the environment stores nothing" '[ -z "$(stored "$c1")" ]'
FAKE_EDIT=1 "$GS" :app:assembleDebug; git checkout -q code
check "an edit during the build stores nothing" '[ -z "$(stored "$c1")" ]'
echo x > new-file; "$GS" :app:assembleDebug; rm new-file
check "an untracked file stores nothing" '[ -z "$(stored "$c1")" ]'
"$GS" :termux-shared:testDebugUnitTest --tests X :app:assembleDebug -Pwayland=true 2> "$T/err"
check "a clean build is stored, with the two ABIs devices use" '[ "$(ls "$(stored "$c1")" | tr "\n" " ")" = "arm64-v8a.apk info x86_64.apk " ]'
check "no note before the first build" '! grep -q "already built" "$T/err"'
"$GS" :app:assembleDebug 2> "$T/err"; check "a second build says where the APK is" 'grep -q "already built: $APK_STORE" "$T/err"'
check "only the type that was asked for is stored" '[ -z "$(stored "$c1" staging)" ]'

echo two > code; git commit -qam "second"; c2="$(git rev-parse HEAD)"
"$GS" :app:assembleStaging; "$GS" :app:assembleDebug
echo three > code; git commit -qam "third"; c3="$(git rev-parse HEAD)"
check "get finds a parent commit" '[ "$(cat "$("$AS" get "HEAD^1")")" = "two debug x86_64" ]'
check "get takes the ABI and the type" '[ "$(cat "$("$AS" get "${c2:0:9}" --type staging --abi arm64-v8a)")" = "two staging arm64-v8a" ]'
check "the first version is still the first version" '[ "$(cat "$("$AS" get "$c1")")" = "one debug x86_64" ]'
out="$("$AS" get HEAD 2> "$T/err")"; rc=$?
check "a missing commit exits 1 and names the nearest" '[ $rc = 1 ] && [ -z "$out" ] && grep -q "nearest stored before it: ${c2:0:10}, 1 " "$T/err"'
check "get works outside a repo, by hash" '[ "$(cd / && cat "$("$AS" get "${c1:0:9}")")" = "one debug x86_64" ]'
git worktree add -q --detach ../old "$c1"
check "every worktree sees the same store" '[ "$(cd ../old && cat "$("$AS" get trunk^1)")" = "two debug x86_64" ]'
"$AS" save --type debug --commit "$c1" 2>/dev/null
check "save refuses when the checkout has moved on" '[ $? = 2 ] && [ -z "$(stored "$c3")" ]'
echo dirty > code; "$AS" save --type debug 2>/dev/null; check "save refuses a changed checkout" '[ $? = 2 ] && [ -z "$(stored "$c3")" ]'

"$AS" put app/build/outputs/apk/debug/*_x86_64.apk before-glass --abi x86_64 > "$T/out"
"$AS" put app/build/outputs/apk/debug/*_arm64-v8a.apk before-glass --abi arm64-v8a >/dev/null
check "put keeps a build under a name, one ABI beside the other" '[ -f "$(cat "$T/out")" ] && [ "$(cat "$("$AS" get before-glass --abi arm64-v8a)")" = "two debug arm64-v8a" ]'
"$AS" put code ../evil --abi x86_64 2>/dev/null; check "put refuses a name with a path" '[ $? = 2 ] && [ ! -e "$APK_STORE/evil" ]'
n=0; for name in "$c3-debug" "${c1:0:8}" trunk; do "$AS" put code "$name" --abi x86_64 >/dev/null 2>&1 && n=1; done
check "put refuses a name that means a commit" '[ $n = 0 ]'
"$AS" put code dock.old.2 --abi x86_64 >/dev/null; touch -d "-2 days" "$APK_STORE/app-repo/dock.old.2"; "$AS" prune
check "a named build with .old. in it is no leftover" '[ -f "$APK_STORE/app-repo/dock.old.2/x86_64.apk" ]'; rm -rf "$APK_STORE/app-repo/dock.old.2"
check "ls lists and filters" '[ "$("$AS" ls | wc -l)" = 4 ] && "$AS" ls second | grep -q "${c2:0:10} staging"'

# The limit: 300 MB sparse files against 1 GB, so the oldest entry goes. A trunk commit counts as three days newer.
git checkout -q code; git checkout -q -b side; rm -rf "$APK_STORE"
big() { # <name or hash-type> <days unused>
  mkdir -p "$APK_STORE/app-repo/$1"; truncate -s 300M "$APK_STORE/app-repo/$1/x86_64.apk"
  printf 'git=%s\nsubject=s\n' "$T/app-repo/.git" > "$APK_STORE/app-repo/$1/info"; touch -d "-$2 days" "$APK_STORE/app-repo/$1/info"
}
big "$c1-debug" 4; big branch-old 2; big branch-new 0; APK_STORE_GB=1 "$AS" prune
check "under the limit nothing goes" '[ "$("$AS" ls | wc -l)" = 3 ]'
big "$c2-debug" 9; APK_STORE_GB=1 "$AS" prune 2>/dev/null
check "over it the longest unused goes" '[ ! -e "$APK_STORE/app-repo/$c2-debug" ] && [ "$("$AS" ls | wc -l)" = 3 ]'
big "$c3-debug" 0; APK_STORE_GB=1 "$AS" prune 2>/dev/null
check "a trunk commit outlives a branch build two days newer" '[ -e "$APK_STORE/app-repo/$c1-debug" ] && [ ! -e "$APK_STORE/app-repo/branch-old" ]'
git config --unset claude.mainBranch; big old-one 8; APK_STORE_GB=1 "$AS" prune 2>/dev/null
check "the limit holds with no main branch set" '[ ! -e "$APK_STORE/app-repo/old-one" ] && [ "$("$AS" ls | wc -l)" = 3 ]'
mkdir -p "$T/My/keep"; mv "$APK_STORE" "$T/My Disk"; export APK_STORE="$T/My Disk"; big old-two 8; APK_STORE_GB=1 "$AS" prune 2>/dev/null
check "a store path with a space loses only its own entry" '[ -d "$T/My/keep" ] && [ ! -e "$APK_STORE/app-repo/old-two" ] && [ "$("$AS" ls | wc -l)" = 3 ]'
"$AS" get branch-new >/dev/null; check "nothing half-written is left" '[ -z "$(find "$APK_STORE" -name ".new.*" -o -name "*.old.*")" ]'
check "help is the header and nothing else" '"$AS" --help | tail -1 | grep -q "what others compare with"'
exit $fail
