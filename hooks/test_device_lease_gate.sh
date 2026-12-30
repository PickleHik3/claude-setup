#!/usr/bin/env bash
# device-lease-gate cases: empty stdout = allow, "deny" in stdout = deny.
cd "$(dirname "$0")" || exit 1
fail=0
L=$(mktemp -d); trap 'rm -rf "$L"' EXIT
now=$(date +%s)
lease() { # name owner expires [serial]
  { echo "owner=$2"; echo "purpose=a check"; echo "expires=$3"; [ -z "${4:-}" ] || echo "serial=$4"; } > "$L/$1"
}
lease phone other $((now + 600)) 100.64.0.9:5555
lease emu other $((now + 600)) emulator-5554
lease emu2 me $((now + 600)) emulator-5556
lease tablet other $((now - 5)) 100.64.0.7:5555
lease 192.168.1.5_5555 other $((now + 600))
check() {  # name expected command
  json=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","session_id":"me","tool_input":{"command":sys.argv[1]}}))' "$3")
  out=$(printf '%s' "$json" | AD_LEASES="$L" AD_OWNER=me python3 device-lease-gate.py)
  got=allow; [[ $out == *deny* ]] && got=deny
  if [[ $got == "$2" ]]; then echo "ok   $1 -> $got"; else echo "FAIL $1: wanted $2, got $got"; fail=1; fi
}
check "read on a phone another session leased" deny 'adb -s 100.64.0.9:5555 shell dumpsys activity'
check "install on it" deny 'adb -s 100.64.0.9:5555 install -r app.apk'
check "later in a chain" deny 'ad -s phone lease acquire "x" | tail -1; adb -s 100.64.0.9:5555 shell pidof com.x'
check "absolute adb" deny '/opt/sdk/platform-tools/adb -s emulator-5554 shell input tap 1 1'
check "ANDROID_SERIAL" deny 'ANDROID_SERIAL=emulator-5554 adb shell getprop'
check "inside bash -c" deny "bash -c 'adb -s emulator-5554 logcat -d'"
check "a lease on a bare serial" deny 'adb -s 192.168.1.5:5555 shell ls'
check "option before -s" deny 'adb -H localhost -s emulator-5554 shell ls'
check "my own lease" allow 'adb -s emulator-5556 install -r app.apk'
check "a lapsed lease" allow 'adb -s 100.64.0.7:5555 shell ls'
check "a device nobody leased" allow 'adb -s emulator-5560 shell ls'
check "adb with no serial" allow 'adb devices -l'
check "adb connect" allow 'adb connect 100.64.0.9:5555'
check "adb on another host" allow "ssh host 'adb -s emulator-5554 shell ls'"
check "adb only as an argument" allow 'which adb; echo "adb -s emulator-5554"'
check "the serial of another command" allow 'scrcpy -s emulator-5554'
check "ad itself" allow 'ad -s phone shot out.png'
check "no adb at all" allow 'ls -la'
printf 'word=busy\nsaid=need it back\nserial=me.phone:5555\nserial=100.64.0.5:5555\n' > "$L/.word.HW1"
printf 'word=free\nsaid=take it\nserial=100.64.0.4:5555\n' > "$L/.word.HW2"
lease mine me $((now + 600)) 100.64.0.5:5555
check "a phone its user has back, by any address, my lease or not" deny 'adb -s 100.64.0.5:5555 shell input tap 1 1'
check "and by its name" deny 'adb -s me.phone:5555 logcat -d'
check "a phone they gave" allow 'adb -s 100.64.0.4:5555 shell ls'
printf 'said=x\nat=1\nby=manual\nserial=emulator-5558\n' > "$L/.ban.emu3"
lease emu3 me $((now + 600)) emulator-5558
check "an emulator the user banned, my lease or not" deny 'adb -s emulator-5558 shell getprop'
rm "$L/.ban.emu3"
check "and once they allow it again" allow 'adb -s emulator-5558 shell getprop'
check "unbalanced quote fails open" allow "adb -s emulator-5554 shell 'echo"
exit $fail
