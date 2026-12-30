#!/usr/bin/env bash
# stop-servers cases, on real servers that this test starts in a scratch folder of its own.
cd "$(dirname "$0")" || exit 1
HOOK="$PWD/stop-servers.py"
T="$(mktemp -d)"; S="$T/claude-$(id -u)/s/1/scratchpad"; mkdir -p "$S" "$T/project"
pids=(); trap 'kill -9 "${pids[@]}" 2>/dev/null; rm -rf "$T"' EXIT
fail=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
cat >"$T/server.py" <<'P'
import signal, socket, sys, time
if "stubborn" in sys.argv: signal.signal(signal.SIGTERM, signal.SIG_IGN)
if "quiet" not in sys.argv:
    s = socket.socket(socket.AF_INET6 if "six" in sys.argv else socket.AF_INET); s.bind(("::1" if "six" in sys.argv else "127.0.0.1", 0)); s.listen()
open(sys.argv[1], "w").close()
time.sleep(60)
P
# A program of its own, as adb is: a copy of Python under another name, which /proc then shows.
PY="$(python3 -c 'import os,sys; print(os.path.realpath(sys.executable))')"; cp "$PY" "$T/project/adb"; cp "$PY" "$S/built"
start() { # <name> <session> <folder> [word...]     PROGRAM=what runs it
  local name="$1" session="$2" dir="$3"; shift 3
  pushd "$dir" >/dev/null || exit 1
  CLAUDE_CODE_SESSION_ID="$session" CLAUDE_CODE_TMPDIR="$T" "${PROGRAM:-python3}" "$T/server.py" "$T/up-$name" "$@" &
  declare -g "$name=$!"; pids+=($!); disown; popd >/dev/null || exit 1
  for _ in $(seq 100); do [ -e "$T/up-$name" ] && return; sleep 0.05; done; echo "FAIL $name never came up"; exit 1
}
alive() { kill -0 "$1" 2>/dev/null; }
end() { printf '{"session_id":"%s","reason":"other"}' "$1" | python3 "$HOOK" 2>"$T/err"; }

start infolder me "$S"; start byword me "$T/project" "--log=$S/x"; start six me "$S" six; start stubborn me "$S" stubborn
start other you "$S"; start project me "$T/project"; start quiet me "$S" quiet
PROGRAM="$T/project/adb" start daemon me "$S"; PROGRAM="$S/built" start built me "$T/project"
end me; rc=$?
check "a server standing in the scratch folder is stopped" '! alive $infolder'
check "so is one whose command names it" '! alive $byword'
check "and one that listens on IPv6" '! alive $six'
check "and one that ignores the first signal" '! alive $stubborn'
check "and a program that lies there" '! alive $built'
check "a daemon that only stands there, as adb may, stays" 'alive $daemon'
check "another session's stays" 'alive $other'
check "one run from a project stays" 'alive $project'
check "a program that serves nothing stays" 'alive $quiet'
check "the user is told, with the ports" '[ $rc = 2 ] && grep -qE "^no error, it stopped what this session left running: python3 server.py .*\(port [0-9]+\)" "$T/err"'
end me; check "nothing left: silent" '[ $? = 0 ] && [ ! -s "$T/err" ]'
for bad in '' '{}' 'no json' '[]' '{"session_id":""}'; do
  printf '%s' "$bad" | python3 "$HOOK" 2>"$T/err"; check "input '$bad' does nothing" '[ $? = 0 ] && [ ! -s "$T/err" ] && alive $other'
done
[ $fail = 0 ] && echo "all passed"; exit $fail
