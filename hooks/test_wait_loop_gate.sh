#!/usr/bin/env bash
# wait-loop-gate cases: empty stdout = allow, "deny" in stdout = deny.
cd "$(dirname "$0")" || exit 1
fail=0
check() {  # name expected command
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$3")
  out=$(printf '%s' "$json" | python3 wait-loop-gate.py)
  got=allow; [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got"; fail=1; fi
}
check "until ! pgrep -f" deny 'until ! pgrep -f "contract-tests.sh"; do sleep 5; done'
check "while pgrep -f gradle" deny 'while pgrep -f "gradle-wrapper.jar :app:testDebugUnitTest" >/dev/null; do sleep 10; done'
check "until grep -q log" deny 'until grep -q BUILD log; do sleep 5; done'
check "while ! grep -q" deny 'while ! grep -q DONE out.log; do sleep 2; done'
check "pgrep only in the body" deny 'while true; do pgrep gradle || break; sleep 3; done'
check "loop after a chain" deny 'cd /tmp && until ! pgrep -x java; do sleep 5; done; echo done'
check "multi-line loop" deny $'until ! pgrep -f x\ndo\n  sleep 5\ndone'
check "ssh-wrapped loop" deny "ssh host 'until ! pgrep -f build.sh; do sleep 5; done'"
check "bash -c loop" deny "bash -c 'while ! grep -q ok log; do sleep 1; done'"
check "assignment-prefixed pgrep" deny 'until ! LC_ALL=C pgrep -x worker; do sleep 5; done'
check "env-wrapped pgrep" deny 'while env LC_ALL=C pgrep -x worker; do sleep 5; done'
check "timeout-wrapped pgrep" deny 'until ! timeout 5 pgrep -x worker; do sleep 5; done'
check "remote pgrep in local loop condition" deny "while ssh host 'pgrep -x worker'; do sleep 5; done"
check "remote grep -q with local sleep" deny "until ssh host 'grep -q DONE log'; do sleep 5; done"
check "quoted separator in output text" allow "printf '%s\\n' ';' while pgrep"
check "grep literal -q after --" allow 'while read -r line; do grep -- -q "$line"; sleep 1; done < files'
check "pgrep in an if condition" deny 'while true; do if pgrep -x worker; then sleep 5; else break; fi; done'
check "comment before multiline poll" deny $'# don\'t wait here\nuntil ! pgrep -x worker; do sleep 5; done'
check "pgrep only in a comment" allow $'while read x; do echo $x; done < f # until pgrep -x w'
check "grep -e consumes literal -q" allow 'while read -r f; do grep -e '"'-q'"' "$f"; sleep 1; done < files'
check "grep --regexp=value is not quiet" allow 'while read -r f; do grep --regexp=-q "$f"; sleep 1; done < files'
check "grep -qe is quiet" deny 'until grep -qe DONE log; do sleep 5; done'
check "grep -qm1 is quiet" deny 'until grep -qm1 DONE log; do sleep 5; done'
check "grep -sqm1 is quiet" deny 'until grep -sqm1 DONE log; do sleep 5; done'
check "grep -m1q is not quiet" allow 'while read -r f; do grep -m1q "$f"; sleep 1; done < files'
check "polling example in a quoted heredoc" allow $'cat > notes.md <<\'EOF\'\nuntil ! pgrep -f build; do sleep 5; done\nEOF'
check "polling example in an unquoted heredoc, tabbed terminator" allow $'cat <<-END\nuntil ! pgrep -f build; do sleep 5; done\n\tEND\nls'
check "real loop after a heredoc" deny $'cat <<\'EOF\'\nhello\nEOF\nuntil ! pgrep -f build; do sleep 5; done'
check "single pgrep" allow 'pgrep -x java'
check "pgrep in a subshell, no loop" allow 'echo $(pgrep -x java)'
check "while read loop" allow 'while read -r line; do echo "$line"; done < file'
check "while read from a pipe" allow 'git log --oneline | while read h m; do echo $h; done'
check "for loop" allow 'for f in a b c; do echo $f; sleep 1; done'
check "grep -q without a loop" allow 'grep -q BUILD log && echo found'
check "grep -q in a for loop, no sleep" allow 'for f in *.log; do grep -q ERROR "$f" && echo "$f"; done'
check "while with sleep, no polling" allow 'while read x; do sleep 1; done < list'
check "loop text only in a string" allow 'echo "until ! pgrep -f x; do sleep 5; done"'
check "no loop at all" allow 'ls -la'
check "empty command" allow ''
out=$(printf '%s' '{"tool_name":"Read","tool_input":{"file_path":"/x"}}' | python3 wait-loop-gate.py)
[[ -z $out ]] && echo "ok   non-Bash tool -> allow" || { echo "FAIL non-Bash tool"; fail=1; }
out=$(printf 'not json' | python3 wait-loop-gate.py)
[[ -z $out ]] && echo "ok   malformed input fails open -> allow" || { echo "FAIL malformed input"; fail=1; }
exit $fail
