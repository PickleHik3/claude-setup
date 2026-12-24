#!/usr/bin/env bash
# gradle-gate cases: empty stdout = allow, "deny" in stdout = deny.
cd "$(dirname "$0")" || exit 1
fail=0
WITH="$PWD/../bin:$PATH"
# A PATH without gradle-slot: python and coreutils only.
BARE="$(mktemp -d)"; trap 'rm -rf "$BARE"' EXIT
ln -s "$(command -v python3)" "$BARE/python3"
run() {  # path command
  local json
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$2")
  printf '%s' "$json" | PATH="$1" "$BARE/python3" gradle-gate.py
}
check() {  # name expected command  (gradle-slot on PATH)
  local out got=allow
  out=$(run "$WITH" "$3"); [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got"; fail=1; fi
}
check_bare() {  # name expected command  (gradle-slot not on PATH)
  local out got=allow
  out=$(run "$BARE" "$3"); [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got"; fail=1; fi
}
check "./gradlew build" deny './gradlew build'
check "bare gradlew" deny 'gradlew :app:test'
check "absolute path" deny '/abs/wt/gradlew :app:compileDebugKotlin'
check "parent path" deny '../gradlew assembleDebug'
check "no args" deny './gradlew'
check "after cd chain" deny 'cd app/wt-x && ./gradlew :app:compileDebugKotlin'
check "after semicolon" deny 'echo hi; ./gradlew build'
check "in a pipe" deny './gradlew build 2>&1 | tail -5'
check "background" deny './gradlew build &'
check "sh ./gradlew" deny 'sh ./gradlew build'
check "bash gradlew" deny 'bash gradlew build'
check "bash -c" deny "bash -c './gradlew build'"
check "ssh host" deny "ssh host 'cd x && ./gradlew build'"
check "timeout wrapper" deny 'timeout 600 ./gradlew test'
check "env assignment" deny 'GRADLE_OPTS=x ./gradlew build'
check "env wrapper" deny 'env JAVA_HOME=/x ./gradlew build'
check "nice wrapper" deny 'nice -n 5 ./gradlew build'
check "after a heredoc" deny $'cat <<\'EOF\'\nhi\nEOF\n./gradlew build'
check "gradlew --stop" deny './gradlew --stop'
check "gradle-slot --stop" deny 'gradle-slot --stop'
check "stop in a chain" deny 'cd x && ./gradlew build --stop'
check "version" allow './gradlew --version'
check "-v" allow './gradlew -v'
check "help" allow './gradlew --help'
check "status" allow './gradlew --status'
check "version plus task is a build" deny './gradlew --version build'
check "gradle-slot" allow 'gradle-slot :app:compileDebugJavaWithJavac'
check "suite: all modules" deny 'gradle-slot testDebugUnitTest'
check "suite: one module" deny 'gradle-slot :app:testDebugUnitTest -Pwayland=false'
check "suite: plain test" deny 'gradle-slot :app:test'
check "suite: release variant" deny 'gradle-slot :termux-shared:testReleaseUnitTest'
check "suite: in a chain" deny 'cd wt && gradle-slot :app:testDebugUnitTest 2>&1 | tail'
check "suite: other var only" deny 'X=1 gradle-slot testDebugUnitTest'
check "suite: FULL_SUITE resets per command" deny 'FULL_SUITE=1 true; gradle-slot testDebugUnitTest'
check "tests filter" allow "gradle-slot :app:testDebugUnitTest --tests 'com.termux.app.FooTest'"
check "tests= filter" allow 'gradle-slot :app:testDebugUnitTest --tests=com.termux.app.FooTest'
check "package filter" allow "gradle-slot :app:testDebugUnitTest --tests 'com.termux.app.controlbar.*'"
check "touched-tests filters" allow 'gradle-slot :app:testDebugUnitTest $(scripts/touched-tests.sh v2-redesign)'
check "touched-tests, then a task and a log" allow 'cd wt && gradle-slot :app:testDebugUnitTest $(scripts/touched-tests.sh v2-redesign 2>/dev/null) :app:assembleDebug > x.log 2>&1'
check "touched-tests in quotes or backticks" allow 'gradle-slot :app:testDebugUnitTest `scripts/touched-tests.sh dev`'
check "another substitution" deny 'gradle-slot :app:testDebugUnitTest $(cat notes.txt)'
check "touched-tests in another command" deny 'scripts/touched-tests.sh v2-redesign; gradle-slot :app:testDebugUnitTest'
check "touched-tests, then a bare suite" deny 'gradle-slot :app:testDebugUnitTest $(scripts/touched-tests.sh dev) && gradle-slot :app:testDebugUnitTest'
check "FULL_SUITE=1" allow 'FULL_SUITE=1 gradle-slot testDebugUnitTest --continue'
check "compile unit tests" allow 'gradle-slot :app:compileDebugUnitTestJavaWithJavac'
check "testing-named non-test task" allow 'gradle-slot :app:testDebugUnitTestReport'
check "suite script" allow 'scripts/full-suite.sh /tmp/x.log'
check "gradle-slot status" allow 'gradle-slot --status'
check "gradle-slot --run suite" allow 'gradle-slot --run --slots 2 -- ./run-suite.sh'
check "git add gradlew" allow 'git add gradlew'
check "cat gradlew" allow 'cat gradlew'
check "chmod +x gradlew" allow 'chmod +x gradlew'
check "grep -n x gradlew" allow 'grep -n x gradlew'
check "ls gradlew" allow 'ls gradlew'
check "gradlew in a heredoc" allow $'cat > notes.md <<\'EOF\'\n./gradlew build\nEOF'
check "gradlew in a comment" allow $'ls # ./gradlew build'
check "gradlew in an echo string" allow 'echo "run ./gradlew build"'
check "no gradle at all" allow 'ls -la'
check "empty command" allow ''
check "quoted env value with space" deny 'GRADLE_OPTS="-Xmx2g -Dx=1" ./gradlew build'
check "quoted env value, --stop" deny 'FOO="a b" ./gradlew --stop'
check "single-quoted env value" deny "FOO='a b' ./gradlew build"
check "version with 2>&1" allow './gradlew --version 2>&1'
check "help to /dev/null" allow './gradlew --help > /dev/null'
check "version 2>/dev/null" allow './gradlew -v 2>/dev/null'
check "version &>f" allow './gradlew --version &>f'
check "version >>f" allow './gradlew --version >>f'
check "build 2>&1 | tail" deny './gradlew build 2>&1 | tail'
check "build > log" deny './gradlew build > log'
check "command -v gradlew" allow 'command -v gradlew'
check "command -V gradlew" allow 'command -V gradlew'
check "type gradlew" allow 'type gradlew'
check "which gradlew" allow 'which gradlew'
check "system gradle --stop" deny 'gradle --stop'
check "system gradle build" allow 'gradle build'
check "quoted separator text" allow "echo 'a; ./gradlew build'"
check_bare "bare gradlew without gradle-slot" allow './gradlew build'
check_bare "bash -c without gradle-slot" allow "bash -c './gradlew build'"
check_bare "--stop without gradle-slot" deny './gradlew --stop'
out=$(printf '%s' '{"tool_name":"Read","tool_input":{"file_path":"/x"}}' | python3 gradle-gate.py)
if [[ -z $out ]]; then echo "ok   other tool -> allow"; else echo "FAIL other tool"; fail=1; fi
out=$(printf 'not json' | python3 gradle-gate.py)
if [[ -z $out ]]; then echo "ok   bad input -> allow"; else echo "FAIL bad input"; fail=1; fi
[[ $fail == 0 ]] && echo "all passed"
exit $fail
