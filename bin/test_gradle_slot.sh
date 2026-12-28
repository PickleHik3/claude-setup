#!/usr/bin/env bash
# gradle-slot tests with a fake gradlew; no real Gradle runs.
cd "$(dirname "$0")" || exit 1
GS="$PWD/gradle-slot"
T="$(mktemp -d)"
trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$T"' EXIT
export GRADLE_SLOTS_DIR="$T/locks" GRADLE_SLOT_POLL=0.3 HOME="$T/home"
unset GRADLE_SLOT_HELD GRADLE_SLOTS GRADLE_SLOT_LABEL GRADLE_SLOT_CAP GRADLE_SLOT_WORKERS GRADLE_SLOT_LOG \
  GRADLE_USER_HOME XDG_STATE_HOME GRADLE_SLOT_DAEMON CLAUDE_CODE_SESSION_ID
export GRADLE_SLOT_MEM_GB=0  # this machine's own memory must not hold a check up
export GRADLE_SLOT_DAEMONS=0  # the checks up to "A daemon of its own" read Gradle's arguments as given
mkdir -p "$T/proj/sub" "$T/home"
cat > "$T/proj/gradlew" <<'EOS'
#!/bin/sh
echo "$PWD|$*" >> "$FAKE_LOG"
[ -n "$FAKE_PIDFILE" ] && echo $$ > "$FAKE_PIDFILE"
[ -n "$FAKE_SLEEP" ] && sleep "$FAKE_SLEEP"
exit "${FAKE_RC:-0}"
EOS
chmod +x "$T/proj/gradlew"
export FAKE_LOG="$T/log"
fail=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fail=1; }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }
waitfor() { # <file> <text>: up to ~10 s
  local i; for i in $(seq 1 100); do grep -q "$2" "$1" 2>/dev/null && return 0; sleep 0.1; done; return 1
}

export GRADLE_SLOTS=1
cd "$T/proj" || exit 1
FAKE_RC=7 "$GS" :app:build --info; rc=$?
check "args, cwd and exit status pass through" '[ $rc = 7 ] && [ "$(cat $FAKE_LOG)" = "$T/proj|:app:build --info" ]'
: > "$FAKE_LOG"
(cd sub && "$GS" build)
check "gradlew found from a subdir, cwd kept" '[ "$(cat $FAKE_LOG)" = "$T/proj/sub|build" ]'
(cd / && "$GS" x 2>/dev/null); check "no gradlew exits 2" '[ $? = 2 ]'

# A whole unit suite runs only on purpose; the filter is read as Gradle gets it.
: > "$FAKE_LOG"; F="--tests a.B" E=""
"$GS" :app:testDebugUnitTest $F; check "filter from a variable runs" '[ $? = 0 ]'
"$GS" :app:testDebugUnitTest $E 2> "$T/err0"; check "an empty one exits 2" '[ $? = 2 ] && grep -q "no --tests" "$T/err0"'
"$GS" testDebugUnitTest 2>/dev/null; check "all modules exits 2" '[ $? = 2 ]'
FULL_SUITE=1 "$GS" testDebugUnitTest; check "FULL_SUITE=1 runs it" '[ $? = 0 ]'
"$GS" --label "full-suite wt" -- testDebugUnitTest; check "full-suite.sh's label runs it" '[ $? = 0 ]'
GRADLE_SLOT_HELD=1 "$GS" testDebugUnitTest; check "a script inside a slot runs it" '[ $? = 0 ]'
"$GS" build -x test; check "an excluded test task runs" '[ $? = 0 ]'
check "only those reached Gradle" '[ "$(wc -l < "$FAKE_LOG")" = 5 ]'

# N=1: second call waits behind the first.
: > "$FAKE_LOG"
FAKE_SLEEP=2 "$GS" --label first slow1 & p1=$!
waitfor "$T/locks/slot-1.owner" first
"$GS" --status > "$T/st"
check "status shows the holder" 'grep -q "slot 1: held by first, pid $p1" "$T/st"'
"$GS" fast 2> "$T/err2"
check "second call prints waiting line" 'grep -q "waiting for a Gradle slot (held by: first .* slow1" "$T/err2"'
check "second call reports the slot it got" 'grep -q "got Gradle slot 1 after" "$T/err2"'
check "second ran after first" '[ "$(sed -n 2p $FAKE_LOG | cut -d"|" -f2)" = fast ]'
wait "$p1"
check "owner note removed on exit" '[ ! -e "$T/locks/slot-1.owner" ]'

# N=2.
export GRADLE_SLOTS=2
FAKE_SLEEP=1 "$GS" --label a one & pa=$!
waitfor "$T/locks/slot-1.owner" a
"$GS" --status > "$T/st"
check "status: one held, one free" 'grep -q "slot 1: held by a" "$T/st" && grep -q "slot 2: free" "$T/st"'
FAKE_SLEEP=1 "$GS" --label b two & pb=$!
waitfor "$T/locks/slot-2.owner" b
"$GS" --slots 2 both 2> "$T/err3"
check "--slots 2 waits for both" 'grep -q "waiting for a Gradle slot" "$T/err3" && grep -q "got Gradle slot 1 2 after" "$T/err3"'
wait "$pa" "$pb"

# SIGKILL frees the slot.
export GRADLE_SLOTS=1
FAKE_PIDFILE="$T/fakepid" FAKE_SLEEP=30 "$GS" --label doomed hang & pk=$!
waitfor "$T/locks/slot-1.owner" doomed
kill -9 "$pk"; wait "$pk" 2>/dev/null
kill "$(cat "$T/fakepid")" 2>/dev/null
"$GS" --status > "$T/st"
check "SIGKILL frees the slot" 'grep -q "slot 1: free" "$T/st"'
"$GS" afterkill 2> "$T/err4"
check "next call runs without waiting" '! grep -q waiting "$T/err4"'

# Nested call takes no slot.
FAKE_SLEEP=1 "$GS" --label outer o & po=$!
waitfor "$T/locks/slot-1.owner" outer
GRADLE_SLOT_HELD=1 "$GS" nested 2> "$T/err5"
check "nested call does not wait" '! grep -q waiting "$T/err5" && grep -q "|nested" "$FAKE_LOG"'
wait "$po"

# --run holds a slot while the command runs.
"$GS" --run --label runner -- sleep 2 & pr=$!
waitfor "$T/locks/slot-1.owner" runner
"$GS" --status > "$T/st"
check "--run holds a slot" 'grep -q "slot 1: held by runner" "$T/st"'
wait "$pr"
"$GS" --run -- sh -c 'echo "$GRADLE_SLOT_HELD" > "$0"' "$T/held"
check "--run sets GRADLE_SLOT_HELD for the child" '[ "$(cat $T/held)" = 1 ]'

# stdin reaches the child.
out=$(printf 'y\n' | "$GS" --run -- bash -c 'read x; echo got=$x')
check "stdin reaches the child" '[ "$out" = got=y ]'

# A signal while queued cleans up promptly.
FAKE_SLEEP=3 "$GS" --label holder h & ph=$!
waitfor "$T/locks/slot-1.owner" holder
"$GS" queued-one 2>/dev/null & pq=$!
waitfor "$T/locks/wait-$pq" pid
kill -TERM "$pq"; sleep 1.5
check "TERM while queued removes the wait note" '[ ! -e "$T/locks/wait-$pq" ]'
wait "$pq" 2>/dev/null; wait "$ph"

# A raised slot count in the config file reaches a build that is already waiting.
unset GRADLE_SLOTS
mkdir -p "$HOME/.config/gradle-slots"; echo 1 > "$HOME/.config/gradle-slots/slots"
rm -rf "$T/locks"; : > "$FAKE_LOG"
FAKE_SLEEP=5 "$GS" --label holder hold & ph=$!
waitfor "$T/locks/slot-1.owner" holder
"$GS" --label late late 2> "$T/late.err" & pl=$!
waitfor "$T/late.err" "waiting for a Gradle slot"
echo 2 > "$HOME/.config/gradle-slots/slots"
waitfor "$FAKE_LOG" "late$"
check "raised count reaches a waiting build" 'grep -q "late$" "$FAKE_LOG" && kill -0 $ph 2>/dev/null'
wait $pl; kill $ph 2>/dev/null; wait $ph 2>/dev/null

# The worker cap. The project's own limit is 12, as in termux-launcher.
echo "org.gradle.workers.max=12" > "$T/proj/gradle.properties"
export GRADLE_SLOTS=3
rm -rf "$T/locks"; : > "$FAKE_LOG"
"$GS" alone
check "a build alone keeps the project's limit" '[ "$(tail -1 $FAKE_LOG)" = "$T/proj|alone" ]'
FAKE_SLEEP=60 FAKE_PIDFILE="$T/fakepid" "$GS" --label holder hold & ph=$!
waitfor "$T/locks/slot-1.owner" holder
last() { tail -1 "$FAKE_LOG" | cut -d"|" -f2; }
"$GS" busy 2> "$T/cap.err"
check "beside another build: 4 workers, and it says so" '[ "$(last)" = "--max-workers=4 busy" ] && grep -q "max-workers=4" "$T/cap.err"'
"$GS" --slots 2 suite 2>/dev/null
check "two slots: 8 workers" '[ "$(last)" = "--max-workers=8 suite" ]'
"$GS" own --max-workers=9 2>/dev/null
check "a build's own --max-workers stays" '[ "$(last)" = "own --max-workers=9" ]'
GRADLE_SLOT_WORKERS=0 "$GS" off 2>/dev/null
check "0 turns the cap off" '[ "$(last)" = off ]'
GRADLE_SLOT_WORKERS=12 "$GS" high 2>/dev/null
check "the cap never raises the project's limit" '[ "$(last)" = high ]'
echo 3 > "$HOME/.config/gradle-slots/workers"
"$GS" conf 2>/dev/null
check "workers per slot from the config file" '[ "$(last)" = "--max-workers=3 conf" ]'
rm "$HOME/.config/gradle-slots/workers"
"$GS" --run -- "$GS" inner 2>/dev/null
check "a build nested in --run gets the cap" '[ "$(last)" = "--max-workers=4 inner" ]'
check "and the --run job's log line shows it" '[ "$(tail -1 "$HOME/.local/state/gradle-slots/jobs.tsv" | cut -f3,7 | tr "\t" " ")" = "run:gradle-slot 4" ]'

# Memory: a build beside others waits while it is short; one alone does not.
mem() { echo "MemAvailable: $(( $1 * 1048576 )) kB" > "$T/meminfo.new"; mv "$T/meminfo.new" "$T/meminfo"; }
export GRADLE_SLOT_MEMINFO="$T/meminfo"; unset GRADLE_SLOT_MEM_GB
mem 9; "$GS" --label tight tight 2> "$T/mem.err" & pm=$!
waitfor "$T/mem.err" "waiting for memory: 9 GB available, a build beside others starts at 10 GB"
check "short of memory beside another build: it waits and says so" 'kill -0 $pm && [ "$(last)" != "--max-workers=4 tight" ]'
"$GS" --status > "$T/st"; check "status says what it waits for" 'grep -q "held by tight, .*(waiting for memory) tight" "$T/st"'
mem 10; wait $pm
check "it runs once there is enough" '[ $? = 0 ] && [ "$(last)" = "--max-workers=4 tight" ] && grep -q "got Gradle slot" "$T/mem.err"'
mem 2; echo 2 > "$HOME/.config/gradle-slots/mem-gb"; timeout 10 "$GS" fits 2>/dev/null
check "the limit from the config file" '[ "$(last)" = "--max-workers=4 fits" ]'
rm "$HOME/.config/gradle-slots/mem-gb"; GRADLE_SLOT_MEM_GB=0 timeout 10 "$GS" off 2>/dev/null
check "0 turns it off" '[ "$(last)" = "--max-workers=4 off" ]'
GRADLE_SLOT_MEMINFO=/nope timeout 10 "$GS" blind 2>/dev/null
check "no reading, no wait" '[ "$(last)" = "--max-workers=4 blind" ]'
"$GS" quits 2> "$T/mem.err" & pm=$!
waitfor "$T/mem.err" "waiting for memory"; kill -TERM $pm; wait $pm
check "it can leave while it waits, and frees its slot" '[ $? = 143 ] && "$GS" --status | grep -q "slot 2: free"'
"$GS" lastone 2> "$T/mem.err" & pm=$!
waitfor "$T/mem.err" "waiting for memory"
kill "$(cat "$T/fakepid")"; wait $ph 2>/dev/null; wait $pm
check "when the other build ends it goes, uncapped" '[ $? = 0 ] && [ "$(last)" = lastone ]'
timeout 10 "$GS" single 2> "$T/mem.err"; check "a build alone never waits for memory" '[ "$(last)" = single ] && [ ! -s "$T/mem.err" ]'
export GRADLE_SLOT_MEM_GB=0; unset GRADLE_SLOT_MEMINFO
FAKE_SLEEP=60 FAKE_PIDFILE="$T/fakepid" "$GS" --label holder hold & ph=$!
waitfor "$T/locks/slot-1.owner" holder

# The job log.
J="$HOME/.local/state/gradle-slots/jobs.tsv"
row() { tail -1 "$J" | cut -f"$1"; }
FAKE_RC=3 FAKE_SLEEP=1 "$GS" --label lab :app:testDebugUnitTest --tests 'a.B*' --tests=c.D -Psecret=hunter2 -P other=hunter3 2>/dev/null
check "log: label, tasks and filter count" '[ "$(row 2)" = lab ] && [ "$(row 3)" = ":app:testDebugUnitTest (tests:2)" ]'
check "log: no option values" '! grep -q hunter "$J"'
check "help is the header and nothing else" '"$GS" --help | tail -1 | grep -q "docs/gradle-slots.md"'
check "log: slots, others, workers, result" '[ "$(row 4,5,6,7,12 | tr "\t" " ")" = "1 3 1 4 3" ]'
check "log: held time" '[ "$(row 9)" -ge 1 ]'
"$GS" --project-prop k=hunter4 --warning-mode all --some-new-option k=hunter5 build 2>/dev/null
check "log: no value of a long option or an unknown one" '[ "$(row 3)" = build ] && ! grep -q hunter "$J"'
check "log: header once, every row 12 fields" '[ "$(grep -c ^start "$J")" = 1 ] && [ "$(awk -F"\t" "NF!=12" "$J" | wc -l)" = 0 ]'
GRADLE_SLOTS=1 "$GS" --label quitter q 2>/dev/null & pq=$!
waitfor "$T/locks/wait-$pq" pid; sleep 1.2
kill -TERM "$pq"; wait "$pq"
check "log: a job that left the queue" '[ "$(row 2)" = quitter ] && [ "$(row 12)" = queued ] && [ "$(row 8)" -ge 1 ]'
n=$(wc -l < "$J"); GRADLE_SLOT_LOG=/proc/nope/x "$GS" nolog 2>/dev/null; rc=$?
check "an unwritable log does not fail the build" '[ $rc = 0 ] && [ "$(wc -l < "$J")" = "$n" ]'
kill "$(cat "$T/fakepid")" 2>/dev/null; wait "$ph" 2>/dev/null

# A daemon of its own for each slot, and one build at a time in a checkout.
export GRADLE_SLOT_DAEMONS=1 GRADLE_SLOTS=3 FAKE_LOG="$T/log2" GS
unset FAKE_SLEEP FAKE_RC FAKE_PIDFILE
mkdir -p "$T/a"; cd "$T/a" || exit 1
git init -q .; git config user.email x@x; git config user.name x
cat > gradlew <<'EOS'
#!/bin/sh
echo "start $*" >> "$FAKE_LOG"
sleep "${FAKE_SLEEP:-0}"
[ -n "$NEST" ] && NEST= "$GS" inner
echo "end $*" >> "$FAKE_LOG"
EOS
chmod +x gradlew; git add -A; git commit -qm x; git worktree add -q "$T/b" 2>/dev/null
FAKE_SLEEP=2 "$GS" one 2>/dev/null & p1=$!
waitfor "$FAKE_LOG" "start .*one"
"$GS" two 2> "$T/e2" & p2=$!
(cd "$T/b" && "$GS" other 2> "$T/e3")
check "another worktree builds beside it" '! grep -q "this checkout" "$T/e3" && ! grep -q "end .*one" "$FAKE_LOG"'
wait "$p1" "$p2"
check "a second build in the same checkout waits" '[ "$(grep -n "start .*two" "$FAKE_LOG" | cut -d: -f1)" -gt "$(grep -n "end .*one" "$FAKE_LOG" | cut -d: -f1)" ]'
check "and says which build it waits for" 'grep -q "waiting for the other build in this checkout (a one, since" "$T/e2"'
check "each slot has its daemon" 'grep -q "daemon-1 .*one" "$FAKE_LOG" && grep -q "daemon-2 .*other" "$FAKE_LOG"'
: > "$FAKE_LOG"; NEST=1 timeout 20 "$GS" outer 2>/dev/null
check "a nested build runs at once, on the same daemon" '[ "$(grep -c "start .*daemon-1 " "$FAKE_LOG")" = 2 ]'
: > "$FAKE_LOG"; "$GS" one --no-daemon 2>/dev/null
check "--no-daemon is left alone" '! grep -q registry "$FAKE_LOG"'
FAKE_SLEEP=30 "$GS" held 2>/dev/null & p1=$!
waitfor "$FAKE_LOG" "start .*held"
"$GS" --label leaver gone 2>/dev/null & p2=$!
sleep 1.5
check "status counts a build that waits for its checkout" '"$GS" --status | grep -q "queued: 1"'
kill -TERM "$p2"; wait "$p2"
check "a build can leave while it waits for its checkout" '[ "$(row 2)" = leaver ] && [ "$(row 12)" = queued ]'
kill -9 "$p1"; wait "$p1" 2>/dev/null
FAKE_SLEEP=0 timeout 20 "$GS" after 2> "$T/e4"
check "a killed gradle-slot leaves no checkout lock with its gradlew" 'grep -q "end .*after" "$FAKE_LOG" && ! grep -q "this checkout" "$T/e4" && ! grep -q "end .*held" "$FAKE_LOG"'
"$GS" build -Psecret=hunter2 2>/dev/null
check "the checkout's note holds no option value" '! grep -q hunter "$(git rev-parse --absolute-git-dir)/gradle-slot.owner"'

# A filter that no test answered to, beside one that a test did.
export GRADLE_SLOT_DAEMONS=0 GRADLE_SLOT_LOG="$T/state/jobs.tsv" CLAUDE_CODE_SESSION_ID=s-1; cd "$T/proj" || exit 1
R="$T/proj/app/build/test-results/testDebugUnitTest"; mkdir -p "$R"
result() { # <class> <method>
  printf '<testsuite name="%s">\n  <testcase name="%s" classname="%s" time="0.1"/>\n</testsuite>\n' "$1" "$2" "$1" > "$R/TEST-$1.xml"
}
result a.b.OneTest 'opens the page'; result a.b.RowTest 'sizes[2]'; result 'a.c.OuterTest$Inner' works
slot() { "$GS" :app:testDebugUnitTest "$@" 2> "$T/e5"; }
for good in 'a.b.OneTest' 'a.b.*' 'OneTest' '*RowTest' 'a.b.One*' 'a.b.RowTest.sizes' '*opens*' 'a.c.OuterTest' 'a.c.OuterTest.Inner'; do
  slot --tests "$good"; check "a filter that matches passes: $good" '[ $? = 0 ]'
done
slot --tests a.b.OneTest --tests 'a.b.TwoTest'; rc=$?
check "a filter that matches nothing fails the run and is named" '[ $rc = 1 ] && grep -q "no test in :app:testDebugUnitTest matches --tests .a.b.TwoTest." "$T/e5" && ! grep -q OneTest "$T/e5"'
check "and the job log says it failed" '[ "$(tail -1 "$GRADLE_SLOT_LOG" | cut -f12)" = 1 ]'
slot --tests=a.b.OneTest --tests=a.b; check "a package without its star matches nothing" '[ $? = 1 ]'
"$GS" :app:testDebugUnitTest --tests a.b.OneTest :lib:testDebugUnitTest --tests z.Z 2>/dev/null
check "a task that left no results is not judged" '[ $? = 0 ]'
mkdir -p "$T/proj/lib/build/test-results/testDebugUnitTest"; cp "$R"/TEST-a.b.OneTest.xml "$T/proj/lib/build/test-results/testDebugUnitTest/"
"$GS" :app:testDebugUnitTest --tests a.b.RowTest :lib:testDebugUnitTest --tests a.b.RowTest 2> "$T/e5"
check "each filter counts for its own task" '[ $? = 1 ] && grep -q "in :lib:testDebugUnitTest" "$T/e5" && ! grep -q "in :app:" "$T/e5"'
"$GS" :app:testDebugUnitTest --tests a.b.OneTest --tests no.touched.tests; check "a picker's word for no tests is no mistake" '[ $? = 0 ]'
"$GS" :app:testDebugUnitTest --tests a.b.OneTest :lib:testDebugUnitTest --tests a.b.RowTest -x :app:testDebugUnitTest 2> "$T/e5"
check "a filter of a task left out with -x ran nothing" '[ $? = 1 ] && grep -q "in :app:" "$T/e5"'
"$GS" :app:testDebugUnitTest --console plain --tests 'a.b.two words' 2> "$T/e5"
check "an option's value is no task, and a filter with a space is named whole" 'grep -q "in :app:testDebugUnitTest matches --tests .a.b.two words." "$T/e5"'
echo '<testsuite><testcase name="opens()" classname="a.b.FiveTest"/><testcase name="Opens the door" classname="a.b.SaidTest"/></testsuite>' | tee "$R/TEST-a.b.FiveTest.xml" > "$R/TEST-a.b.SaidTest.xml"
slot --tests a.b.FiveTest.opens --tests a.b.SaidTest.opens; check "JUnit 5 writes a method with () or by its display name" '[ $? = 0 ]'
slot --tests a.b.OneTest --tests a.b.FiveTest.shuts; check "a method that is not there is still named" '[ $? = 1 ]'
FAKE_RC=5 "$GS" :app:testDebugUnitTest --tests a.b.None 2>/dev/null; check "a build that failed keeps its own exit status" '[ $? = 5 ]'

# The failures of a session, shown once at its next prompt.
hook() { printf '{"session_id":"%s","prompt":"x \\"session_id\\": \\"no\\""}' "$1" | "$HOOK"; }
HOOK="$(dirname "$GS")/../hooks/gradle-failures.sh"; rm -rf "$T/state/failed"
"$GS" fine; check "a build that passed leaves no note" '[ ! -e "$T/state/failed/s-1" ] && [ -z "$(hook s-1)" ]'
FAKE_RC=1 "$GS" --label wt-x :app:assembleDebug -Psecret=hunter2 | tail -1
slot --tests a.b.OneTest --tests a.b.None
CLAUDE_CODE_SESSION_ID=s-2 FAKE_RC=1 "$GS" theirs
hook s-1 > "$T/said"
check "the hook names each failed build of the session" 'grep -q "wt-x: :app:assembleDebug, exit 1$" "$T/said" && grep -q "exit 1 (a filter matched no test)" "$T/said" && ! grep -q -e theirs -e hunter "$T/said"'
check "once" '[ -z "$(hook s-1)" ] && [ -n "$(hook s-2)" ] && [ -z "$(ls "$T/state/failed")" ]'
for i in $(seq 23); do echo "build $i"; done > "$T/state/failed/s-1"; hook s-1 > "$T/said"
check "many are cut to the last ones, and that is said" 'grep -q "(3 older ones" "$T/said" && grep -q "build 4$" "$T/said" && ! grep -q "build 3$" "$T/said"'
touch -d '9 days ago' "$T/state/failed/s-old"; FAKE_RC=1 "$GS" again; hook s-1 > /dev/null
check "a note nobody read goes after a week" '[ ! -e "$T/state/failed/s-old" ]'
FAKE_SLEEP=20 "$GS" stopped 2>/dev/null & p1=$!
waitfor "$FAKE_LOG" stopped; sleep 0.3; kill -TERM "$p1"; wait "$p1"
check "a build that was stopped is no failure" '[ -z "$(hook s-1)" ]'
(unset CLAUDE_CODE_SESSION_ID; FAKE_RC=1 "$GS" byhand); check "nor is one run by hand noted" '[ -z "$(ls "$T/state/failed")" ]'
check "the hook is quiet on input it cannot read" '[ -z "$(echo nonsense | "$HOOK")" ] && echo nonsense | "$HOOK"'

# The test classes that are red in this checkout.
git init -q "$T/proj"
red() { sort "$(git rev-parse --absolute-git-dir)/gradle-slot.red" 2>/dev/null | tr '\n' ' '; }
verdict() { # <class> <failures>
  printf '<testsuite name="%s" tests="1" skipped="0" failures="%s" errors="0">\n  <testcase name="t" classname="%s"/>\n</testsuite>\n' "$1" "$2" "$1" > "$R/TEST-$1.xml"
}
rm -f "$R"/*.xml "$(git rev-parse --absolute-git-dir)/gradle-slot.red"
FAKE_RC=1 "$GS" :app:assembleDebug; check "a build without tests makes nothing red" '[ -z "$(red)" ]'
FAKE_RC=1 slot --tests a.b.OneTest; check "tests that did not compile are red as the build" '[ "$(red)" = "build " ]'
verdict a.b.OneTest 2; verdict a.b.RowTest 0; touch -d '+5 seconds' "$R"/*.xml
FAKE_RC=1 slot --tests 'a.b.*'; check "the classes that failed are red" '[ "$(red)" = "a.b.OneTest " ]'
"$GS" :app:assembleDebug; check "a build that passed does not clear them" '[ "$(red)" = "a.b.OneTest " ]'
rm "$R/TEST-a.b.OneTest.xml"
slot --tests a.b.RowTest; check "nor do other tests that passed" '[ "$(red)" = "a.b.OneTest " ]'
FAKE_RC=143 slot --tests a.b.RowTest; check "nor a run that was stopped" '[ "$(red)" = "a.b.OneTest " ]'
verdict a.b.OneTest 0; slot --tests a.b.OneTest
check "passing themselves does" '[ -z "$(red)" ] && [ ! -e "$(git rev-parse --absolute-git-dir)/gradle-slot.red" ]'

[ $fail = 0 ] && echo "all passed"
exit $fail
