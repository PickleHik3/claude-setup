#!/usr/bin/env bash
# gradle-slot-report tests on a made-up log.
cd "$(dirname "$0")" || exit 1
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fail=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
n=$(date +%s); L="$T/jobs.tsv"
row() { local IFS=$'\t'; echo "$*" >> "$L"; }
row start label work slots of others workers waited_s held_s cpu_busy_pct mem_free_gb result
row $n a ":app:assembleDebug" 1 6 0 - 0 40 30 20 0
row $n b ":app:testDebugUnitTest (tests:2)" 1 6 2 4 200 50 80 20 1
row $n c "testDebugUnitTest" 2 6 1 8 0 600 70 20 0
row $n d ":app:lintDebug" 1 6 0 - 90 0 - - queued
row $((n - 30 * 86400)) old "x" 1 6 0 - 0 9 9 9 0
echo "torn line" >> "$L"
./gradle-slot-report --log "$L" > "$T/out"
check "counts this week's jobs and the one that left the queue" 'grep -q "^4 jobs in 7 days, 1 left" "$T/out"'
check "waits per day" 'grep -qE "^20[0-9-]+ +4 +2 +1 +200 +200 +200" "$T/out"'
check "kinds, alone or capped" 'grep -qE "^build +alone +1 +40" "$T/out" && grep -qE "^some tests +others, capped +1 +50 .* 1$" "$T/out" && grep -qE "^full suite +others, capped +1 +600" "$T/out"'
check "CPU by slots in use" 'grep -qE "^3 +2 " "$T/out"'
check "--days reaches further back" './gradle-slot-report --days 60 --log "$L" | grep -q "^5 jobs"'
check "no log: says so, exits 1" '! ./gradle-slot-report --log "$T/none" 2> "$T/err" && grep -q none "$T/err"'
[ $fail = 0 ] && echo "all passed"
exit $fail
