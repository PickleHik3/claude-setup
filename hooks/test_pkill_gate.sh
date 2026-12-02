#!/usr/bin/env bash
# pkill-gate cases: empty stdout = allow, "deny" in stdout = deny.
cd "$(dirname "$0")" || exit 1
fail=0
check() {  # name expected command
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$3")
  out=$(printf '%s' "$json" | python3 pkill-gate.py)
  got=allow; [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got"; fail=1; fi
}
check "pkill -f quoted pattern" deny 'pkill -f "ad -s pong logcat"'
check "pkill -f in a chain" deny 'cd /tmp && pkill -f logcat; echo done'
check "pkill -9 -f" deny 'pkill -9 -f full-suite.sh'
check "combined flags -fx" deny 'pkill -fx tail'
check "--full" deny 'pkill --full scripts/perf-linux-windows.sh'
check "absolute path" deny '/usr/bin/pkill -f logcat'
check "bracket pattern" allow "pkill -f '[l]ogcat'"
check "pkill by name, no -f" allow 'pkill gtk3-demo'
check "pkill -P parent" allow 'pkill -TERM -P 1234'
check "kill by pid" allow 'kill $(cat /tmp/pid)'
check "pkill only in a string" allow 'echo "never use pkill -f here"'
check "pkill -f inside ssh to another host" deny "ssh host 'pkill -f gtk3-demo'"
check "pgrep -f quoted pattern" deny 'pgrep -f "contract-tests.sh"'
check "pgrep -fl in a chain" deny 'cd /tmp && pgrep -fl logcat | head'
check "pgrep -f bracket pattern" allow "pgrep -f '[c]ontract-tests.sh'"
check "pgrep by name, no -f" allow 'pgrep gtk3-demo'
check "pgrep -f inside ssh" deny "ssh host 'pgrep -f gtk3-demo'"
check "pgrep with long delimiter option" deny "pgrep -f --delimiter '[,]' worker"
check "pgrep with uid option" deny 'pgrep -f -u 1000 worker'
check "pgrep --opt=value" deny 'pgrep -f --parent=1 worker'
check "pgrep bracket after option value" allow "pgrep -f -d , '[w]orker'"
check "quoted separator in output text" allow "echo ';' && pgrep -f '[w]orker'"
check "quoted separator then pgrep -f" deny "printf '%s\\n' ';' ; pgrep -f worker"
json=$(python3 -c 'import json; print(json.dumps({"tool_name":"Bash","tool_input":{"command":"pgrep -f worker"}}))')
out=$(printf '%s' "$json" | python3 pkill-gate.py)
if [[ $out == *"pgrep -f '[w]orker'"* && $out != *pkill* ]]; then echo "ok   pgrep denial guidance"; else echo "FAIL pgrep denial guidance: $out"; fail=1; fi
check "comment before pgrep -f" deny $'# it\'s a comment\npgrep -f worker'
check "pgrep -f only in a comment" allow $'echo hi # pgrep -f worker\nls'
check "pgrep -f example in a heredoc" allow $'cat <<\'EOF\'\npgrep -f worker\nEOF'
check "pgrep -f after a heredoc" deny $'cat <<\'EOF\'\nx\nEOF\npgrep -f worker'
check "no pkill at all" allow 'ls -la'
check "other tool is ignored" allow ''
out=$(printf '%s' '{"tool_name":"Read","tool_input":{"file_path":"/x"}}' | python3 pkill-gate.py)
[[ -z $out ]] && echo "ok   non-Bash tool -> allow" || { echo "FAIL non-Bash tool"; fail=1; }
out=$(printf 'not json' | python3 pkill-gate.py)
[[ -z $out ]] && echo "ok   malformed input fails open -> allow" || { echo "FAIL malformed input"; fail=1; }
exit $fail
