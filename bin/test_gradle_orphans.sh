#!/usr/bin/env bash
# gradle-orphans tests with fake workers in a temp dir; --under keeps real workers out of it.
cd "$(dirname "$0")" || exit 1
GO="$PWD/gradle-orphans"
T="$(mktemp -d)"
trap 'kill $(cat "$T"/*.pid) 2>/dev/null; rm -rf "$T"' EXIT
fail=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
mkdir -p "$T/a" "$T/b" "$T/gone"
cp "$(command -v bash)" "$T/java"
cat > "$T/worker.py" <<'P'
import os, signal, sys, time
if "stubborn" in sys.argv: signal.signal(signal.SIGTERM, signal.SIG_IGN)
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(60)
P
MAIN=worker.org.gradle.process.internal.worker.GradleWorkerMain
worker() { # <name> <dir> [extra]: a worker whose parent has exited
  (cd "$T/$2" && { python3 "$T/worker.py" "$T/$1.pid" $MAIN "Gradle Test Executor 7" ${3:-} >/dev/null 2>&1 & })
}
worker orphan a; worker deleted gone; worker stubborn a stubborn; worker elsewhere b
(cd "$T/a" && { python3 "$T/worker.py" "$T/other.pid" "Gradle Test Executor 7" >/dev/null 2>&1 & })
# One whose parent "java" is alive.
(cd "$T/a" && exec "$T/java" -c "python3 '$T/worker.py' '$T/owned.pid' $MAIN 'Gradle Test Executor 8' & wait") & pj=$!
for n in orphan deleted stubborn elsewhere other owned; do
  for i in $(seq 1 50); do [ -s "$T/$n.pid" ] && break; sleep 0.1; done
done
rmdir "$T/gone"
pid() { cat "$T/$1.pid"; }
alive() { [ -d "/proc/$(pid "$1")" ]; }

check "young workers are left alone" '"$GO" --under "$T" | grep -q "no orphaned"'
"$GO" --under "$T" --min-age 0 > "$T/list"
check "lists orphans, one in a deleted directory too" 'grep -q "orphan $(pid orphan) " "$T/list" && grep -q "orphan $(pid deleted) .*deleted" "$T/list"'
check "a worker with a live java parent is not listed" '! grep -q " $(pid owned) " "$T/list"'
check "a process that only carries the name is not listed" '! grep -q " $(pid other) " "$T/list"'
check "listing stops nothing" 'alive orphan && alive deleted'
"$GO" --kill --under "$T/a" --min-age 0 > /dev/null; rc=$?
check "--kill stops them, one that ignores TERM too" '[ $rc = 0 ] && ! alive orphan && ! alive stubborn'
check "--under keeps to its directory" 'alive elsewhere && alive deleted'
check "owned and unrelated processes live on" 'alive owned && alive other'
kill "$(pid owned)"; wait $pj 2>/dev/null
[ $fail = 0 ] && echo "all passed"
exit $fail
