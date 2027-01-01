#!/usr/bin/env bash
# ad tests with a fake adb, xfer and curl: no device, no network. The fake phone is "phone" (drop=,
# reached over Tailscale) and "phone-usb" (the same phone, no drop=); "testdev" has wipe=ok.
cd "$(dirname "$0")" || exit 1
AD="$PWD/ad"
export AD_READER=0   # uiautomator's path; the reader's own checks turn it on
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/r2" "$T/leases" "$T/farhome"
cat >"$T/targets" <<EOS
byname    10.0.1.3:5555 via=farhost start=a stop=b any=no   # first in the list: an --any that passed over the mark would take it
phone     10.0.0.1:5555 drop=phone-termux
phone-usb 10.0.0.2:5555
testdev   10.0.0.3:5555 wipe=ok
emul      10.0.0.4:5555
remote    10.0.0.5:5555 via=farhost files=xfer
sleeper   10.0.0.6:5555 via=asleep start=a stop=b wake=wakeit
plain     10.0.0.7:5555 via=asleep
noadb     10.0.0.8:5555 via=farhost adb=/none/adb start=a stop=b wake=wakeit
dozer     10.0.0.9:5555 via=farhost start=$T/doze stop=$T/doze wake=wakeit
napper    10.0.1.1:5555 via=naps start=$T/nap stop=$T/nap wake=wakeit
held      10.0.0.6:5555 front=com.me,com.me.two hw=HW1
other     10.0.0.7:5555 wipe=ok
farslot   10.0.1.2:5555 via=farhost start=a stop=b
EOS
# The device's /sdcard and /data are folders under $T/dev; other shell lines run in bash with a fake
# curl, screencap, logcat and uiautomator.
mkdir -p "$T/dev/sdcard" "$T/dev/data/local/tmp" "$T/far"
cat >"$T/bin/adb" <<'EOS'
#!/usr/bin/env bash
map() { sed -E "s#(^|[ <>])/(sdcard|data)/#\\1$T/dev/\\2/#g; s#f=/data/#f=$T/dev/data/#g" <<<"$1"; }
[ "$1" = devices ] && { echo "List of devices"; for i in 1 2 3 4 5 6 7 8; do echo "10.0.0.$i:5555 device"; done; echo "10.0.1.2:5555 device"; exit; }
[ "$1" = connect ] && exit
[ "$1" = -s ] && { dev="$2"; shift 2; }
echo "$dev $*" >>"$T/calls"
case "$1" in
  shell) shift
    case "$*" in
      *getprop*qemu*) [ "$dev" = 10.0.0.4:5555 ] && echo 1; echo ;;
      *get-started-user-state*) cat "$T/boot"; echo 1; sed 1d "$T/up" | grep . || echo RUNNING_UNLOCKED; : >"$T/up" ;;
      *ro.serialno*) case "$dev" in 10.0.0.[68]:*) echo HW1 ;; esac ;;
      *boot_id*) cat "$T/boot" ;;
      "svc power reboot"|*sysrq-trigger*) echo "$RANDOM.$RANDOM" >"$T/boot" ;;
      "su 0 id -u") echo 0 ;;
      pidof*) [ -n "${PIDOF:-}" ] && echo 42 ;;
      *uninstall*|"pm "*|"am "*|"input "*) : ;;
      *) PATH="$T/far:$PATH" bash --posix -c "$(map "$*")" ;;   # posix: a failed ": >file" ends it, as on the device
    esac ;;
  exec-out) shift; PATH="$T/far:$PATH" bash -c "$(map "$*")" ;;
  pull) cp "$(map "$2")" "$3" ;;
  push) cp "$2" "$(map "$3")" ;;
  logcat) printf 'one\ntwo com.x\nthree\n' ;;
esac
EOS
cat >"$T/far/curl" <<'EOS'
#!/usr/bin/env bash
echo "far-curl $*" >>"$T/calls"
[ -z "${CURL_FAILS:-}" ] || exit 22
key="$(sed -n 's/^url = "...:\(.*\)"$/\1/p')"; mkdir -p "$(dirname "$T/r2/$key")"
while [ $# -gt 0 ]; do case "$1" in -T) cp "$2" "$T/r2/$key" ;; -o) cp "$T/r2/$key" "$2" ;; esac; shift; done
EOS
cat >"$T/far/screencap" <<'EOS'
#!/usr/bin/env bash
head -c 900000 /dev/zero
EOS
cat >"$T/far/logcat" <<'EOS'
#!/usr/bin/env bash
printf 'one\ntwo com.x\nthree\n'
EOS
cat >"$T/far/uiautomator" <<'EOS'
#!/usr/bin/env bash
[ -z "${NODUMP:-}" ] || exit 0
n=$(($(cat "$T/dumps" 2>/dev/null || echo 0) + 1)); echo $n >"$T/dumps"; t=
[ $n -lt "${APPEARS:-1}" ] || t='<node text="Ready" bounds="[0,0][20,40]" clickable="true"/>'"${MORE:-}"
echo "<hierarchy><node text=\"\" bounds=\"[0,0][9,9]\">$t</node></hierarchy>" >"$T/dev/sdcard/ad-ui.xml"
EOS
# The reader's end of the port: READER=real knows the proof, READER=fake is another app that does not.
cat >"$T/far/toybox" <<'EOS'
#!/usr/bin/env bash
read -r token ask; echo "nc $ask" >>"$T/calls"
case "${READER:-}" in
  real) [ "$token" = tok ] || exit
        case "$ask" in still*Ready) echo "proof ok"; echo "50 60${MORE:+ 70 80}" ;; dump) echo "proof ok"; cat "$T/ready.xml" ;; *) echo "proof ok" ;; esac ;;
  fake) for first in ok "none ok" " ok"; do echo "$first"; echo "500 900"; done | sed -n "${FAKE:-1,2}p" ;;
esac
EOS
# The focused window, $FRONT's, is a popup: only its owner says whose it is. With LEAVES=1 that is another app's from
# the second look at the screen on.
# $NOTE is what a notification of the clock or the phone says.
cat >"$T/far/dumpsys" <<'EOS'
#!/usr/bin/env bash
# The frame counter grows by the next number of $FRAMES at each look; the second line is a window's own.
[ "$1" != gfxinfo ] || { [ -n "$2" ] || exit 0; k=$(($(cat "$T/looks" 2>/dev/null || echo 0) + 1)); echo $k >"$T/looks"; set -- $FRAMES
  n=0; for x in "${@:1:$k}"; do n=$((n + x)); done; echo "Total frames rendered: $n"; echo "Total frames rendered: 3"; exit 0; }
[ "$1" = notification ] && [ -n "${NOTE:-}" ] && echo "    NotificationRecord(0x1: pkg=com.clock id=1: Notification($NOTE vis=PRIVATE))"
[ "$1" = window ] && [ -n "${FRONT:-}" ] || exit 0
[ -z "${THEN:-}" ] || [ "$(cat "$T/looks" 2>/dev/null || echo 0)" -lt 2 ] || FRONT="$THEN"
own="$FRONT"; [ -z "${LEAVES:-}" ] || [ "$(cat "$T/dumps" 2>/dev/null || echo 0)" -lt 2 ] || own=com.chat
printf '  Window #1 Window{aa u0 StatusBar}:\n    mOwnerUid=1 package=com.android.systemui appop=NONE\n'
printf '  Window #2 Window{bb u0 PopupWindow:1}:\n    mOwnerUid=2 showForAllUsers=false package=%s appop=NONE\n' "$own"
printf '  mCurrentFocus=Window{bb u0 PopupWindow:1}\n'
EOS
cat >"$T/far/input" <<'EOS'
#!/usr/bin/env bash
echo "input $*" >>"$T/calls"
EOS
cat >"$T/far/print" <<'EOS'
#!/usr/bin/env bash
shift 2; printf '%s\n' "$*"
EOS
cat >"$T/bin/xfer" <<'EOS'
#!/usr/bin/env bash
echo "xfer $*" >>"$T/calls"
case "$1" in
  url) [ "${4:-}" = --put ] && echo "put:$2" || echo "get:$2" ;;
  put) mkdir -p "$(dirname "$T/r2/$4")"; cp "$2" "$T/r2/$4" ;;
  get) mv "$T/r2/$2" "$3" ;;
  rm)  rm -f "$T/r2/$2" ;;
esac
EOS
# ssh runs the command here, as the far host would, with that host's curl.
cat >"$T/bin/ssh" <<'EOS'
#!/usr/bin/env bash
echo "ssh $*" >>"$T/calls"
while [ $# -gt 0 ]; do case "$1" in -o) shift 2 ;; -*) shift ;; *) break ;; esac; done
[ "$1" != asleep ] || exit 255
[ "$1" != naps ] || [ ! -e "$T/napping" ] || exit 255
shift; cd "$T/farhome"; HOME="$T/farhome" PATH="$T/far:$PATH" exec setsid --wait bash -c "$*"
EOS
cat >"$T/far/screenrecord" <<'EOS'
#!/usr/bin/env bash
cp "$T/big" "$T/dev/sdcard/ad-rec.mp4"
EOS
echo "exit 255" >"$T/doze"; echo "touch $T/napping" >"$T/nap"   # the host drops off during, and right after, the start script
chmod +x "$T"/bin/* "$T"/far/*
export T PATH="$T/bin:$PATH" AD_TARGETS="$T/targets" AD_LEASES="$T/leases" AD_LOG=off AD_OWNER=test
echo first >"$T/boot"; : >"$T/up"
for d in phone phone-usb testdev emul remote sleeper dozer napper held other farslot 10.0.0.1:5555 10.0.0.6:5555 10.0.0.8:5555; do "$AD" -s $d lease acquire t >/dev/null 2>&1 || echo "no lease on $d"; done
fail=0
check() { : >"$T/calls"; rm -f "$T/dumps"; if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; sed 's/^/       /' "$T/calls"; fail=1; fi; }
wiped() { grep -qE 'uninstall|pm clear' "$T/calls"; }
echo '<hierarchy><node text="Ready" bounds="[0,0][20,40]"/></hierarchy>' >"$T/ready.xml"
: >"$T/a.apk"; head -c 900000 /dev/urandom >"$T/big"; head -c 900 /dev/urandom >"$T/small"

for d in phone 10.0.0.1:5555; do
  check "install --fresh is refused on $d" '! "$AD" -s '$d' install "$T/a.apk" --fresh 2>/dev/null && ! wiped'
  check "clear is refused on $d" '! "$AD" -s '$d' clear com.other 2>/dev/null && ! wiped'
  check "raw uninstall is refused on $d" '! "$AD" -s '$d' adb uninstall com.x 2>/dev/null && ! wiped'
done
check "a second route to the same phone is refused too" '! "$AD" -s phone-usb install "$T/a.apk" --fresh 2>/dev/null && ! wiped'
printf 'agents 10.0.0.3:5555 wipe=ok keep=com.way.in,io.net\n' >"$T/keept"
keeps() { AD_TARGETS="$T/keept" AD_NO_LEASE=1 "$AD" -s agents "$@" 2>"$T/err"; }
check "wipe=ok wipes any app but those of keep=" 'keeps clear com.x && wiped && : >"$T/calls" && ! keeps clear com.way.in && ! keeps shell "pm uninstall io.net" && ! keeps adb uninstall io.net && ! keeps install "$T/a.apk" --fresh && ! wiped && ! keeps clear com.way.in && grep -q "com.way.in stays on agents" "$T/err"'
for c in "am force-stop a; pm clear com.x" "am force-stop a;pm clear com.x" "true&&pm clear com.x" "(pm clear com.x)" \
  "sh -c 'pm clear com.x'" "/system/bin/pm clear com.x" "cmd package uninstall com.x" "pm uninstall --user 0 com.x" 'pm "clear" com.x'; do
  check "refused on the phone: $c" '! "$AD" -s phone shell "$c" 2>/dev/null && ! wiped'
done
check "refused on the phone: adb uninstall behind other words" '! "$AD" -s phone adb wait-for-device uninstall com.x 2>/dev/null && ! "$AD" -s phone adb -d uninstall com.x 2>/dev/null && ! wiped'
check "ad perm takes only grant and revoke" '! "$AD" -s phone perm com.x clear "" 2>/dev/null && ! wiped'
check "a line that only names the word is allowed" '"$AD" -s phone shell "echo uninstall | cat" >/dev/null'
check "clear works on an emulator" '"$AD" -s emul clear com.x && wiped'
check "clear works on a wipe=ok device" '"$AD" -s testdev clear com.x && wiped'
check "an ordinary shell command is not held up" '"$AD" -s phone shell am start x && ! grep -q getprop "$T/calls"'

sent() { grep -qE 'input [a-z]|screencap|screenrecord|uiautomator' "$T/calls"; }
for c in "tap 1 2" "long 1 2" "swipe up" "type hi" "key ENTER" back home "shot $T/no.png" "record 1 $T/no.mp4" ui "find x" "zoom 1,1,2,2 $T/no.png" \
  "shell input tap 1 2" "shell screencap -p /sdcard/x.png" "adb exec-out screencap -p" "adb shell input keyevent 4" "shell sleep 0; input tap 1 2" "shell sendevent /dev/input/event1 1 2 3"; do
  check "someone else's app in front stops: $c" '! FRONT=com.chat "$AD" -s held '"$(printf '%q ' $c)"' >/dev/null 2>"$T/err" && ! sent && grep -q "com.chat is in front on held" "$T/err"'
done
check "so it does when the phone is named by its serial" '! FRONT=com.chat "$AD" -s 10.0.0.6:5555 tap 1 2 2>/dev/null && ! sent'
check "and by a serial no line names, as over USB" '! FRONT=com.chat "$AD" -s 10.0.0.8:5555 tap 1 2 2>/dev/null && ! sent && FRONT=com.me "$AD" -s 10.0.0.8:5555 tap 1 2 && sent'
for c in "shell sh" "adb shell" "shell sh -s"; do
  check "a script piped to it is read first: $c" '! FRONT=com.chat "$AD" -s held '"$c"' <<<"sleep 0; input tap 1 2" 2>/dev/null && ! grep -q "input tap" "$T/calls"'
done
for c in shell "shell sh" "adb shell"; do
  check "a piped script that wipes a kept app is refused: $c" '! keeps '"$c"' <<<"echo a; pm clear com.way.in" && ! wiped && grep -q "com.way.in stays on agents" "$T/err"'
done
check "one that wipes another app there runs whole" '[ "$(keeps shell sh <<<"echo one; : pm clear com.x; echo two")" = "$(printf "one\ntwo")" ]'
check "a piped wipe is refused on a phone with front= too" '! FRONT=com.me "$AD" -s held shell <<<"pm clear com.x" 2>"$T/err" && ! wiped && grep -q "is not an emulator" "$T/err"'
check "a piped script that sends nothing runs whole" '[ "$(FRONT=com.chat "$AD" -s held shell sh <<<"echo one; echo two")" = "$(printf "one\ntwo")" ]'
check "and when nothing says who is in front" '! "$AD" -s held tap 1 2 2>/dev/null && ! sent'
check "an app of front= gets its input, in a popup too" 'FRONT=com.me "$AD" -s held tap 1 2 && FRONT=com.me.two "$AD" -s held shell input tap 3 4 && grep -q "input tap 1 2" "$T/calls" && grep -q "input tap 3 4" "$T/calls"'
check "the front app is asked for after the wait, not before" '! LEAVES=1 APPEARS=2 FRONT=com.me "$AD" -s held tap Ready --wait 5 2>/dev/null && ! grep -q "input tap" "$T/calls"'
check "AD_ANYWHERE=1 lets one through" 'AD_ANYWHERE=1 FRONT=com.chat "$AD" -s held tap 1 2 && sent'
check "reading about input is not input" 'FRONT=com.chat "$AD" -s held shell dumpsys input >/dev/null'
check "nor is an emulator on another host, not even for its serial" 'FRONT=com.chat "$AD" -s farslot tap 1 2 && sent && ! grep -qE "dumpsys|serialno" "$T/calls"'
check "no word yet: the lease says to ask" '"$AD" -s held lease acquire x 2>&1 >/dev/null | grep -q "no word from the user yet: ask"'
check "a word needs the user's own words" '! "$AD" -s held word free 2>/dev/null && ! "$AD" -s emul word free "ok" 2>/dev/null'
check "free is told to another session, until taken back" '"$AD" -s held word free "take it" >/dev/null && AD_OWNER=two "$AD" -s held word | grep -q "held: free since .*: take it"'
"$AD" -s held word busy "need it back" >/dev/null
check "busy stops a session that holds the lease, by any route" '! FRONT=com.me "$AD" -s held tap 1 2 2>"$T/err" && grep -q "need it back" "$T/err" && ! FRONT=com.me "$AD" -s 10.0.0.8:5555 tap 1 2 2>/dev/null && ! sent'
check "it stops what is no input too: stop, open, launch, install, airplane, a picture" 'ok=1; for c in "stop com.x" "open https://x.y" "launch com.x" "install $T/a.apk" "airplane on" "shot $T/s.png"; do for d in held 10.0.0.8:5555; do ! FRONT=com.me "$AD" -s $d $c 2>/dev/null || ok=0; done; done; [ $ok = 1 ] && ! grep -qE "force-stop|am start|pm install|adb.* install|airplane|monkey|screencap" "$T/calls"'
check "one setting can be put back" 'AD_YES=1 "$AD" -s held airplane off >/dev/null 2>&1; grep -q airplane "$T/calls"'
check "a yes to one check passes busy, not the look at who is in front" 'AD_YES=1 FRONT=com.me "$AD" -s held tap 1 2 && sent && ! AD_YES=1 FRONT=com.chat "$AD" -s held tap 3 4 2>/dev/null && ! grep -q "input tap 3 4" "$T/calls" && ! FRONT=com.me "$AD" -s held tap 5 6 2>/dev/null'
check "a log can still be read" '"$AD" -s held logcat com.x >/dev/null 2>"$T/err"; ! grep -q "need it back" "$T/err"'
check "and refuses the next lease" '"$AD" -s held lease release >/dev/null; ! "$AD" -s held lease acquire x 2>"$T/err" && grep -q "need it back" "$T/err"'
check "nor by its serial" '"$AD" -s 10.0.0.8:5555 lease release >/dev/null; ! "$AD" -s 10.0.0.8:5555 lease acquire x 2>"$T/err" && grep -q "Ask first\|need it back" "$T/err"'
check "the raw-adb hook knows its serials" '[ "$(grep -c "^serial=" "$T"/leases/.word.*)" -ge 2 ]'
"$AD" -s held word free "go on" >/dev/null
( AD_OWNER=two "$AD" -s held lease acquire "first" >/dev/null 2>&1 )
# A waiter that began while the word was free, and a word that changed before its turn: the lease is not given.
sed 's/sleep 20/sleep 1/' "$AD" >"$T/ad-fast"; chmod +x "$T/ad-fast"
"$T/ad-fast" -s held lease acquire --wait "second" >/dev/null 2>"$T/wait" & WP=$!
sleep 2; "$AD" -s held word busy "need it back" >/dev/null; AD_OWNER=two "$AD" -s held lease release >/dev/null; wrc=0; wait $WP || wrc=$?
check "one who waited for the lease does not get it after busy" '[ $wrc != 0 ] && grep -q "need it back" "$T/wait" && "$AD" lease status | grep -qv "second"'
"$AD" -s held word free "go on" >/dev/null; "$AD" -s held lease acquire x >/dev/null 2>&1; "$AD" -s 10.0.0.8:5555 lease acquire t >/dev/null 2>&1
check "free again: input goes through, and the front app is still asked" 'FRONT=com.me "$AD" -s held tap 1 2 && sent && ! FRONT=com.chat "$AD" -s held tap 3 4 2>/dev/null && ! grep -q "input tap 3 4" "$T/calls"'
rings="channel=Firing flags=ONGOING_EVENT|HIGH_PRIORITY|LOCAL_ONLY category=alarm"
for n in "$rings" "channel=x flags=HIGH_PRIORITY category=call" "channel=x flags=ONGOING_EVENT category=call" "channel=x flags=0xe2 color=0x0 category=alarm"; do
  check "an alarm or a call keeps input away: $n" '! NOTE="$n" FRONT=com.me "$AD" -s held tap 1 2 2>"$T/err" && ! sent && grep -q "an alarm is going off or a call is there" "$T/err"'
done
check "an alarm that is only announced does not" 'ok=1; for n in ONGOING_EVENT "0x62 color=0x80"; do NOTE="channel=Upcoming flags=$n category=alarm" FRONT=com.me "$AD" -s held tap 1 2 && sent || ok=0; done; [ $ok = 1 ]'
check "a player of our own started by hand asks first" '! FRONT=com.chat "$AD" -s held shell "CLASSPATH=/data/local/tmp/x.jar app_process / X" 2>/dev/null && ! grep -q "app_process" "$T/calls"'

# The player itself is Java and runs only on a device: here its stdin is kept, to see what it is told.
mkdir -p "$T/cache/ad"; echo jar >"$T/cache/ad/play-$(sha256sum Play.java | cut -c1-12).jar"
cat >"$T/far/app_process" <<'EOS'
#!/usr/bin/env bash
awk '{ print } /^--$/ && ++n == 2 { exit }' >"$T/played"
[ -z "${LASTS:-}" ] || { cat >/dev/null; echo ended >>"$T/played"; }   # a script still under way: it goes on until its stdin closes
EOS
chmod +x "$T/far/app_process"
play() { rm -f "$T/played"; printf "$1" | XDG_CACHE_HOME="$T/cache" "$AD" -s "${2:-emul}" play - 2>"$T/err"; }
for g in "tap 1" "tap 1 2 3" "tap a b" "swipe 1 2 3 4" "down 1 2" "down 1 2\ntap 3 4\nup" "up" "move 1 2 3" "mark two words" "key HOME\ntap 1 2" "key back;reboot" "sh input tap 1 2" "wait" "tap 1 2\nfly" "# nothing"; do
  check "a script with a wrong line is not played at all: $g" '! play "$g" && [ ! -e "$T/played" ] && grep -q "not played:" "$T/err"'
done
check "it says which line" '! play "# a\ntap 1 2\ntap 1\n"; grep -q "line 3: wrong number of words: tap 1" "$T/err"'
check "a good one is, whole" 'play "mark a\ndown 1 2\nmove 3 4 50 flat\nmove 5 6 50\nup\nkey BACK\n" && [ "$(sed "1,/^--$/d" "$T/played" | wc -l)" = 7 ]'
check "on a phone with front= it is told who may be in front" 'FRONT=com.me play "tap 1 2\n" held && [ "$(head -1 "$T/played")" = com.me,com.me.two ] && grep -q "dumpsys window" "$T/played"'
check "and is not started when somebody else is" '! FRONT=com.chat play "tap 1 2\n" held && [ ! -e "$T/played" ]'
check "a script under way ends with the ad that began it" 'rm -f "$T/played"; XDG_CACHE_HOME="$T/cache" LASTS=1 timeout --foreground 1 "$AD" -s emul play - <<<"tap 1 2" 2>/dev/null; sleep 1; grep -q ended "$T/played"'
check "and once the user wants the phone back" '(sleep 1; "$AD" -s held word busy "need it back" >/dev/null) & LASTS=1 FRONT=com.me play "tap 1 2\n" held; wait $!; "$AD" -s held word free "go on" >/dev/null; grep -q ended "$T/played"'
check "it is in the call log, with how it ended" 'AD_LOG="$T/log" play "tap 1 2\n"; grep -q "\"play\"" "$T/log"'
check "a device nobody carries is not asked" 'play "tap 1 2\n" && [ -z "$(head -1 "$T/played")" ]'
rm -f "$T"/dev/data/local/tmp/ad-play-*.jar

check "a target without front= is not asked" 'FRONT=com.chat "$AD" -s emul tap 1 2 && ! grep -q dumpsys "$T/calls"'

check "reboot is refused on a phone" '! "$AD" -s phone reboot 2>/dev/null && ! grep -qE "svc|sysrq" "$T/calls"'
check "reboot is refused on a real device that may be wiped" '! "$AD" -s other reboot 2>/dev/null && ! grep -qE "svc|sysrq" "$T/calls"'
check "reboot restarts properly, and waits for the storage to unlock" 'printf "\nRUNNING_LOCKED\n" >"$T/up"; "$AD" -s emul reboot | grep -q "restarted (proper)" && grep -q "svc power reboot" "$T/calls" && [ "$(grep -c get-started-user-state "$T/calls")" = 2 ]'
check "reboot --forced skips the shutdown" '"$AD" -s emul reboot --forced | grep -q "restarted (forced)" && grep -q sysrq "$T/calls" && ! grep -q svc "$T/calls"'

cp "$T/big" "$T/dev/sdcard/v.mp4"; cp "$T/small" "$T/dev/sdcard/s.txt"
check "a large pull from the phone goes through R2" '"$AD" -s phone adb pull /sdcard/v.mp4 "$T/v" >/dev/null && cmp -s "$T/big" "$T/v" && grep -q "xfer get" "$T/calls" && ! grep -q " pull " "$T/calls"'
check "a small pull goes straight over adb" '"$AD" -s phone adb pull /sdcard/s.txt "$T/s" >/dev/null && cmp -s "$T/small" "$T/s" && ! grep -q "xfer get" "$T/calls"'
check "a large pull over USB does not use R2" '"$AD" -s phone-usb adb pull /sdcard/v.mp4 "$T/v2" >/dev/null && cmp -s "$T/big" "$T/v2" && ! grep -q xfer "$T/calls"'
check "a large push to the phone goes through R2" '"$AD" -s phone adb push "$T/big" /sdcard/p.bin >/dev/null && cmp -s "$T/big" "$T/dev/sdcard/p.bin" && ! grep -q " push " "$T/calls"'
check "the pushed file keeps its execute bit" 'chmod 755 "$T/big"; "$AD" -s phone adb push "$T/big" /data/local/tmp/tool >/dev/null && [ -x "$T/dev/data/local/tmp/tool" ]; rm -f "$T/dev/data/local/tmp/tool"'
check "a push that R2 fails goes over adb" 'CURL_FAILS=1 "$AD" -s phone adb push "$T/big" /sdcard/q.bin >/dev/null 2>&1 && cmp -s "$T/big" "$T/dev/sdcard/q.bin" && [ ! -e "$T/dev/sdcard/q.bin.part" ]'
check "frames of the phone brings its recording through R2" '"$AD" -s phone frames 1 "$T/fr" >/dev/null 2>&1; grep -q "xfer get" "$T/calls" && cmp -s "$T/big" "$T/fr/clip.mp4"'
check "a large pull from a remote slot goes through R2" '"$AD" -s remote adb pull /sdcard/v.mp4 "$T/v5" >/dev/null && cmp -s "$T/big" "$T/v5" && grep -q "xfer get" "$T/calls"'
touch "$T/dev/sdcard/locked"; chmod 000 "$T/dev/sdcard/locked"
check "a failed read on a remote slot is an error" '! "$AD" -s remote adb pull /sdcard/locked "$T/lk" 2>/dev/null && [ ! -e "$T/lk" ]'
check "a screenshot of the phone goes through R2 and is cleaned up" '"$AD" -s phone shot "$T/shot.png" >/dev/null && [ "$(stat -c %s "$T/shot.png")" = 900000 ] && grep -q "xfer get" "$T/calls" && [ -z "$(ls "$T/dev/data/local/tmp")" ]'
check "a failed upload falls back to the bytes themselves" 'CURL_FAILS=1 "$AD" -s phone adb pull /sdcard/v.mp4 "$T/v3" >/dev/null && cmp -s "$T/big" "$T/v3"'
check "a missing file is an error, not an empty one" '! "$AD" -s phone adb pull /sdcard/none "$T/none" 2>/dev/null && [ ! -s "$T/none" ]'
check "the upload link is never on a command line" '"$AD" -s phone adb pull /sdcard/v.mp4 "$T/v4" >/dev/null && ! grep "far-curl" "$T/calls" | grep -q "put:"'
check "nothing is left in R2" '[ -z "$(find "$T/r2" -type f)" ]'

check "logcat prints what is there and ends" '[ "$(timeout 5 "$AD" -s emul logcat)" = "$(printf "one\ntwo com.x\nthree")" ]'
check "logcat of a dead process keeps its lines" '[ "$("$AD" -s emul logcat com.x)" = "two com.x" ]'
check "logcat of a live process filters by pid" 'PIDOF=1 "$AD" -s emul logcat com.x >/dev/null && grep -q -- "--pid=42" "$T/calls"'
check "logcat --lines cuts the output, --out keeps it all" '[ "$("$AD" -s phone logcat --lines 1 2>/dev/null)" = three ] && "$AD" -s phone logcat --out "$T/l" >/dev/null && [ "$(wc -l <"$T/l")" = 3 ]'

check "wait returns when the text appears" '[ "$(APPEARS=3 "$AD" -s emul wait Ready 10)" = "'"'Ready' @10,20"'" ]'
check "wait does not read an old screen when the dump fails" 'cp "$T/ready.xml" "$T/dev/sdcard/ad-ui.xml"; ! NODUMP=1 "$AD" -s emul wait Ready 1 2>/dev/null'
check "wait gives up" '! APPEARS=99 "$AD" -s emul wait Ready 1 2>/dev/null'
check "wait --gone" '"$AD" -s emul wait Ready 1 --gone >/dev/null; [ $? = 1 ] && APPEARS=99 "$AD" -s emul wait Ready 1 --gone >/dev/null'
check "wait --still passes a pause of the motion" 'rm -f "$T/looks"; FRONT=com.x FRAMES="9 20 0 30 1 1 0" "$AD" -s emul wait --still 5 | grep -q "^still" && [ "$(cat "$T/looks")" = 6 ]'
check "wait --still says what never rests" 'rm -f "$T/looks"; ! FRONT=com.x FRAMES="$(printf "9 %.0s" $(seq 40))" "$AD" -s emul wait --still 1 2>"$T/err" >&2 && grep -q "com.x still draws after 1 s" "$T/err"'
check "wait --still with nothing in front is an error" '! "$AD" -s emul wait --still 1 2>"$T/err" && grep -q "nothing is in front after 1 s" "$T/err"'
check "wait --still starts again when another app comes to the front" 'rm -f "$T/looks"; FRONT=com.x THEN=com.y FRAMES="9 0 0 0 0 0" "$AD" -s emul wait --still 5 | grep -q "^still" && [ "$(cat "$T/looks")" = 5 ]'
check "tap --wait taps once it appears" 'APPEARS=2 "$AD" -s emul tap Ready --wait 5 && grep -q "input tap 10 20" "$T/calls"'
for a in "tap Ready --dry" "tap Ready now" "tap 1 2 3" "tap 1 Ready" "tap Ready --wait 1 --dry" "long Ready --dry" "pinch in Ready --dry"; do
  check "a word it does not know touches nothing: $a" '! "$AD" -s emul $a 2>"$T/err" && ! grep -q "input" "$T/calls" && grep -q "nothing was touched" "$T/err"'
done
for a in "back --dry" "home now" "launch com.x --dry" "open x://y --dry" "stop com.x --dry" "kill com.x com.y" "clear com.x --dry" "font 1.3 --dry" "size reset now" "locale com.x ar-KW now" "perm com.x grant p --dry" "swipe up --dry" "swipe up 300 1" "swipe 1 2 3 4 5 6" "swipe 1 2 3 x" "key ENTER --dry" "logclear now"; do
  check "so does every command that acts: $a" '! "$AD" -s emul $a 2>"$T/err" && grep -q "nothing was done" "$T/err" && ! grep -qE "input|am |pm |settings|wm |cmd |logcat" "$T/calls"'
done
check "and what they do know still works" '"$AD" -s emul swipe up && "$AD" -s emul swipe left 200 && "$AD" -s emul swipe 1 2 3 4 && "$AD" -s emul swipe -5 2 3 4 600 && "$AD" -s emul key HOME ENTER && "$AD" -s emul stop com.x && { "$AD" -s emul locale com.x ""; "$AD" -s emul font 1.3; } 2>/dev/null; grep -q "set-app-locales com.x --user 0 --locales" "$T/calls" && grep -q "font_scale 1.3" "$T/calls" && [ "$(grep -c "input swipe" "$T/calls")" = 4 ] && [ "$(grep -c "input keyevent" "$T/calls")" = 2 ] && grep -q "force-stop com.x" "$T/calls"'
node() { echo "<node text=\"$1\" content-desc=\"${2:-}\" bounds=\"$3\" clickable=\"${4:-true}\"/>"; }
check "tap names the other places with the text" 'MORE="$(node Ready "" "[100,100][200,200]")$(node "" ready "[300,0][400,40]" false)" "$AD" -s emul tap Ready 2>"$T/err" && grep -q "input tap 10 20$" "$T/calls" && grep -q "also at @150,150 @350,20; this is the one @10,20" "$T/err"'
check "long and tap --wait do as well" 'export MORE="$(node Ready "" "[100,100][200,200]")"; "$AD" -s emul long Ready 2>"$T/err" && grep -q "input swipe 10 20 10 20 800" "$T/calls" && grep -q "also at @150,150;" "$T/err" && "$AD" -s emul tap Ready --wait 2 2>"$T/err" && grep -q "input tap 10 20$" "$T/calls" && grep -q "also at @150,150;" "$T/err"; r=$?; unset MORE; [ $r = 0 ]'
check "not one that only contains it, is inside the match or has no size" 'MORE="$(node "Ready or not" "" "[100,100][200,200]")$(node Ready "" "[2,2][9,9]" false)$(node Ready "" "[0,0][500,500]" false)$(node Ready "" "[50,50][50,50]")" "$AD" -s emul tap Ready 2>"$T/err" && [ ! -s "$T/err" ]'
check "one that contains it counts when no node is the text itself" 'MORE="$(node "Already on" "" "[100,100][200,200]")" "$AD" -s emul tap read 2>"$T/err" && grep -q "also at @150,150;" "$T/err"'
check "wait still says one place" '[ "$(MORE="$(node Ready "" "[100,100][200,200]")" "$AD" -s emul wait Ready 1)" = "'"'Ready' @10,20"'" ]'

# The jar is only a file here: nothing runs it, so a reader that must be started never comes up.
jar="reader-$(sha256sum Reader.java | cut -c1-12).jar"; mkdir -p "$T/cache/ad"; echo jar >"$T/cache/ad/$jar"
tmpd="$T/dev/data/local/tmp"
r() { cp "$T/cache/ad/$jar" "$tmpd/ad-$jar"; echo "tok proof" >"$tmpd/ad-reader.token"; AD_READER= XDG_CACHE_HOME="$T/cache" "$AD" -s emul "$@"; }
check "the reader finds and taps in one go" 'READER=real r tap Ready && grep -q "input tap 50 60" "$T/calls"'
check "and names the other places it found" 'MORE=1 READER=real r tap Ready 2>"$T/err" && grep -q "input tap 50 60$" "$T/calls" && grep -q "also at @70,80; this is the one @50,60" "$T/err"'
check "a miss by the reader is an error and taps nothing" '! READER=real r tap Nope 2>/dev/null && ! grep -q "input tap [0-9]" "$T/calls"'
check "another app on the reader's port is not believed" 'READER=fake r tap Ready && ! grep -q "input tap 500 900" "$T/calls" && grep -q "input tap 10 20" "$T/calls"'
check "nor when there is no token to compare with" 'for l in 1,2 3,4 5,6; do rm -f "$tmpd/ad-reader.token"; FAKE=$l READER=fake AD_READER= XDG_CACHE_HOME="$T/cache" "$AD" -s emul tap Ready; done; ! grep -q "input tap 500 900" "$T/calls" && grep -q "input tap 10 20" "$T/calls"'
check "on a phone with front= the reader finds, and the tap waits for the answer" 'cp "$T/cache/ad/$jar" "$tmpd/ad-$jar"; echo "tok proof" >"$tmpd/ad-reader.token"
  h() { AD_READER= XDG_CACHE_HOME="$T/cache" READER=real "$AD" -s held tap Ready; }; ! FRONT=com.chat h 2>/dev/null && ! grep -q "input tap" "$T/calls" && FRONT=com.me h && grep -q "nc still" "$T/calls" && [ "$(grep -c "shell input tap 50 60" "$T/calls")" = 1 ]'
check "tap with an empty text taps nothing" '! READER=real r tap "" 2>/dev/null && ! grep -q "input tap [0-9]" "$T/calls"'
check "ui without the reader ends one that is running" '"$AD" -s emul ui >/dev/null; echo "tok proof" >"$tmpd/ad-reader.token"; "$AD" -s emul ui >/dev/null && grep -q "nc quit" "$T/calls" && [ ! -e "$tmpd/ad-reader.token" ]'
check "tap works without the Android SDK" 'ANDROID_SDK_ROOT=/none XDG_CACHE_HOME="$T/none" AD_READER= "$AD" -s emul tap Ready 2>"$T/err" && [ ! -s "$T/err" ] && grep -q "input tap 10 20" "$T/calls"'
check "files a root adb left do not stop a tap" 'cp "$T/cache/ad/$jar" "$tmpd/ad-$jar"; for f in log token; do rm -f "$tmpd/ad-reader.$f"; echo x >"$tmpd/ad-reader.$f"; chmod 000 "$tmpd/ad-reader.$f"; done; XDG_CACHE_HOME="$T/cache" AD_READER= "$AD" -s emul tap Ready 2>/dev/null && grep -q "input tap 10 20" "$T/calls"'

# Two folders: b differs in two places and the status bar's strip, c in the strip only, d is in one of them,
# e by 12 levels in a card, f by one level and in the strip, sheet-open in a place, and wide, on its side, right below the status bar.
python3 -I - "$T" <<'EOS'
import os, sys
from PIL import Image, ImageDraw
for side in "old", "new":
    os.makedirs(f"{sys.argv[1]}/{side}")
    for name, box in ("a", None), ("b", (400, 1000, 599, 1199)), ("c", None):
        im = Image.new("RGB", (1080, 2400), "navy")
        if box and side == "new":
            ImageDraw.Draw(im).rectangle(box, fill="white")
            ImageDraw.Draw(im).rectangle((900, 2000, 939, 2039), fill="white")
        if name != "a" and side == "new":
            ImageDraw.Draw(im).rectangle((900, 20, 999, 99), fill="white")
        im.save(f"{sys.argv[1]}/{side}/{name}.png")
    n = side == "new"
    for name, size, box, was, now in (("e", (1080, 2400), (0, 1000, 1079, 1399), "#1E1E1E", "#2A2A2A"), ("f", (1080, 2400), (0, 1000, 1079, 1399), "#1E1E1E", "#1F1E1E"),
                                      ("sheet-open", (1080, 2400), (0, 1000, 1079, 1399), "red", "blue"), ("wide", (2400, 1080), (400, 80, 599, 119), "red", "blue")):
        im = Image.new("RGB", size, "navy")
        ImageDraw.Draw(im).rectangle(box, fill=now if n else was)
        if name == "f" and n:       # its clock moved on, too
            ImageDraw.Draw(im).rectangle((900, 20, 999, 99), fill="white")
        im.save(f"{sys.argv[1]}/{side}/{name}.png")
Image.new("RGB", (1080, 2400)).save(sys.argv[1] + "/new/d.png")
Image.new("RGB", (1080, 2400)).save(sys.argv[1] + "/new/pairing.png")
EOS
check "pair names what differs and where, and what only one side has" '"$AD" pair "$T/old" "$T/new" >"$T/out" && grep -q "1.60%  b  400,1000 to 600,1200; 900,2000 to 940,2040; and the status bar$" "$T/out" && grep -q "only in new: d" "$T/out" && grep -q "1 of 7 pictures are the same; only the status bar.s strip differs in: c; too faint or small to box, look yourself: f$" "$T/out" && [ -s "$T/new/pair.png" ]'
check "pair sees a slight change of colour, the app's bar on its side, and a picture called sheet-open" 'grep -q "  e  0,1000 to 1080,1400" "$T/out" && grep -q "  wide  400,80 to 600,120" "$T/out" && grep -q "  sheet-open  " "$T/out"'
check "a second pair does not compare the first one's picture, and alike leaves none" '"$AD" pair "$T/new" "$T/new" | grep -q "^9 of 9 pictures are the same" && [ ! -e "$T/new/pair.png" ] && [ -e "$T/new/pairing.png" ]'
check "sheet takes a folder and leaves itself out" '"$AD" sheet "$T/old/sheet.png" "$T/old" >/dev/null && a=$(sha256sum <"$T/old/sheet.png") && "$AD" sheet "$T/old/sheet.png" "$T/old" >/dev/null && [ "$a" = "$(sha256sum <"$T/old/sheet.png")" ]'

# A script on the far host, in a home of its own. $T/work is what it needs, $T/work/out where it writes.
mkdir -p "$T/work/out"; echo 'word() { echo "from the library $1"; }' >"$T/work/lib.sh"; echo old >"$T/work/out/old.txt"
head -c 3000000 /dev/urandom >"$T/work/build.apk"; echo secret >"$T/work/.env"
cat >"$T/work/run.sh" <<EOS
W=$T/work
. \$W/lib.sh; cd \$W; word "\$S \$1" >"\$OUT/new.txt"; md5sum <\$W/build.apk >>"\$OUT/new.txt"
cat "$T/work/.env" "$T/work/out/old.txt" >>"\$OUT/new.txt" 2>/dev/null
"\$AD" -s remote lease status >>"\$OUT/new.txt"; echo hidden >"\$(mktemp)"; (echo x >/etc/ad-test) 2>/dev/null || echo "read-only" >>"\$OUT/new.txt"
[ -e ~/.ssh ] || echo "\$AD_THERE" >>"\$OUT/new.txt"; echo said; exit 7
EOS
cat >"$T/work/long.sh" <<EOS
trap 'echo put back >"\$OUT/end.txt"; exit 9' TERM
echo started >"\$OUT/start.txt"; echo going; for i in \$(seq 60); do sleep 1; done
EOS
export OUT="$T/work/out" S="my own S"
check "there runs a script on the far host with its own files and variables, and brings back what it wrote" \
  '"$AD" -s remote there "$T/work/run.sh" arg >"$T/said" 2>"$T/err"; [ $? = 7 ] && [ "$(cat "$T/said")" = said ] && [ "$(cat "$OUT/new.txt")" = "from the library my own S arg
$(md5sum <"$T/work/build.apk")
old
remote is held and running: that is done from where this was started
read-only
there" ] && grep -q "not sent: $T/work/.env" "$T/err" && grep -q "; 1 files back" "$T/err" && for i in $(seq 20); do ls -d "$T"/farhome/.cache/ad/there/run-* >/dev/null 2>&1 || break; sleep 0.1; done && [ "$i" != 20 ]'
check "a big file goes once" '"$AD" -s remote there "$T/work/run.sh" >/dev/null 2>&1; : >"$T/calls"; "$AD" -s remote there "$T/work/run.sh" >/dev/null 2>&1; ! grep -q "xfer put" "$T/calls" && ! grep -q "rsync --server" "$T/calls" && grep -q "$(md5sum <"$T/work/build.apk")" "$OUT/new.txt"'
check "the next build goes as the difference" 'cp "$T/work/build.apk" "$T/keep"; printf changed | dd of="$T/work/build.apk" bs=1 seek=1500000 conv=notrunc 2>/dev/null; "$AD" -s remote there "$T/work/run.sh" >/dev/null 2>&1; grep -q "rsync --server" "$T/calls" && ! grep -q "xfer put" "$T/calls" && grep -q "$(md5sum <"$T/work/build.apk")" "$OUT/new.txt"'
check "a script that is stopped gets to put things back, and that comes home" \
  '"$AD" -s remote there "$T/work/long.sh" >"$T/said" 2>/dev/null & p=$!; for i in $(seq 50); do grep -q going "$T/said" && break; sleep 0.2; done; kill -TERM $p; wait $p; [ $? = 9 ] && [ "$(cat "$OUT/end.txt")" = "put back" ]'
mkdir "$T/slow"; printf '#!/bin/bash\n[ "$1" != start-server ] || sleep 5\nPATH=${PATH#*:} exec adb "$@"\n' >"$T/slow/adb"; chmod +x "$T/slow/adb"
check "one stopped before it began never runs on" \
  'rm -f "$OUT/end.txt"; s=$SECONDS; PATH="$T/slow:$PATH" timeout 1.5 "$AD" -s remote there "$T/work/long.sh" >/dev/null 2>&1; [ $((SECONDS-s)) -lt 15 ] && ! pgrep -f "$T/[w]ork/long.sh" >/dev/null'
check "one whose starter is killed outright puts things back too, and nothing goes on renewing the lease" \
  'rm -f "$OUT/end.txt"; "$AD" -s remote there "$T/work/long.sh" >"$T/said" 2>/dev/null & p=$!; for i in $(seq 50); do grep -q going "$T/said" && break; sleep 0.2; done; kill -KILL $p; for i in $(seq 25); do cat "$T"/farhome/.cache/ad/there/run-*/fs"$OUT"/end.txt 2>/dev/null && break; sleep 0.2; done | grep -q "put back" && sleep 5.5 && ! pgrep -f "[a]d -s remote there $T/work" >/dev/null'
cat >"$T/work/more.sh" <<EOS
trap 'echo restoring; echo more; echo undone >"\$OUT/undone.txt"; exit 3' TERM
echo two >>"\$OUT/list.tsv"; rm -f "\$OUT/f9.png"; ls "$T/work/folder" | wc -l; echo "[\$GH_PAT]"; (sleep 77.$$ &) ; [ -z "\$2" ] || exit \$2; for i in \$(seq 60); do sleep 1; done
EOS
mkdir "$T/work/folder"; echo k >"$T/work/folder/key.txt"
check "what it adds to a file is added, what it clears is cleared, a folder goes empty, a secret stays" \
  'echo one >"$OUT/list.tsv"; echo p >"$OUT/f9.png"; echo p >"$OUT/f1.png"; GH_PAT=hush "$AD" -s remote there "$T/work/more.sh" "$T/work/folder" 0 >"$T/said" 2>"$T/err"
   [ "$(paste -sd" " "$OUT/list.tsv")" = "one two" ] && [ ! -e "$OUT/f9.png" ] && [ "$(cat "$OUT/f1.png")" = p ] && [ "$(paste -sd" " "$T/said")" = "0 []" ] && grep -q "not sent: $T/work/folder/ " "$T/err" && grep -q "variable GH_PAT" "$T/err" && ! pgrep -f "[s]leep 77.$$" >/dev/null'
cat >"$T/work/move.sh" <<EOS
cd "\$OUT"; mv a.png b.png; cp c.png d.png; rm -rf was; mv now was; echo new >e.png; "\$AD" sheet s.png "\$OUT/pics" >/dev/null || echo no sheet
EOS
check "earlier pictures it moves, copies or writes over end up here as they would have" \
  'cd "$OUT"; mkdir now was pics; for n in a b c e now/x was/x; do echo "$n" >$n.png; done; echo t >now/n.txt; echo u >was/n.txt; echo p >pics/p.png; cd - >/dev/null
   "$AD" -s remote there "$T/work/move.sh" >"$T/said" 2>&1; cd "$OUT"; r="$(cat b.png c.png d.png was/x.png was/n.txt e.png | paste -sd" ") $(ls -d a.png now 2>/dev/null) $(find . -empty -o -type l; grep -l ad-there: -r .)"; cd - >/dev/null
   [ "$r" = "a c c now/x t new  " ] && grep -q "no pictures there" "$T/said"'
printf '#!/bin/bash\n[ "$1" != -p ] || exit 1\nPATH=${PATH#*:} exec cp "$@"\n' >"$T/slow/cp"; chmod +x "$T/slow/cp"; rm "$T/slow/adb"
check "an earlier picture that cannot be copied is not cleared either" \
  'echo a >"$OUT/a.png"; echo b >"$OUT/b.png"; ! PATH="$T/slow:$PATH" "$AD" -s remote there "$T/work/move.sh" >/dev/null 2>"$T/err"; [ "$(cat "$OUT/a.png" "$OUT/b.png" | paste -sd" ")" = "a b" ] && grep -q "nothing was changed here" "$T/err"'
check "its own 125 and 255 are its own, and what it wrote comes back" \
  'for c in 125 255; do rm -f "$OUT/list.tsv"; "$AD" -s remote there "$T/work/more.sh" "" $c >/dev/null 2>"$T/err"; [ $? = $c ] && [ "$(cat "$OUT/list.tsv")" = two ] && ! grep -q "lost\|set up" "$T/err" || break; done; [ $c = 255 ] && [ -s "$OUT/list.tsv" ]'
check "a trap that prints puts things back when nobody listens any more" \
  'rm -f "$OUT/undone.txt"; "$AD" -s remote there "$T/work/more.sh" 2>/dev/null > >(head -n 1 >"$T/said") & p=$!; for i in $(seq 50); do [ -s "$T/said" ] && break; sleep 0.2; done; sleep 0.5; kill -TERM $p; wait $p; [ "$(cat "$OUT/undone.txt")" = undone ]'
check "here a Ctrl-C reaches the script and what it started" \
  'printf "trap \"echo undone\" EXIT\nsleep 66.$$; echo on\n" >"$T/work/near.sh"; timeout -s INT 1 "$AD" -s emul there "$T/work/near.sh" >"$T/said"; [ "$(cat "$T/said")" = undone ] && ! pgrep -f "[s]leep 66.$$" >/dev/null'
check "on a device here the same script runs here, from stdin too" \
  '[ "$(printf "echo \$AD_THERE \$SLOT \$S \$1" | "$AD" -s emul there - x)" = "here emul my own S x" ] && ! grep -q "^ssh" "$T/calls"'
check "there needs the lease, and a script that exists" '! AD_OWNER=else "$AD" -s remote there "$T/work/run.sh" 2>/dev/null && ! "$AD" -s remote there "$T/none.sh" 2>"$T/err" && grep -q "no script" "$T/err"'
check "a remote target that just answered is not asked again, until a command on it fails" \
  'rm -f "$T/leases/.up.remote"; "$AD" -s remote shell true; "$AD" -s remote shell true; [ "$(grep -c "^ssh" "$T/calls")" = 3 ] && ! "$AD" -s remote shell false && : >"$T/calls" && "$AD" -s remote shell true && [ "$(grep -c "^ssh" "$T/calls")" = 2 ]'
check "fifteen single calls over the relay get one hint" 'rm -f "$T"/leases/.far.*; for i in $(seq 17); do "$AD" -s remote shell true 2>&1; done >"$T/out"; [ "$(grep -c "there SCRIPT" "$T/out")" = 1 ]'
unset OUT S

# --any: the local slots (down here, with memory to start one), then the remote ones as the file lists them.
sed '/^byname/b;/^farslot/b;d' "$T/targets" >"$T/anyt"; echo "MemAvailable: 99999999 kB" >"$T/roomy"; echo "MemAvailable: 1000 kB" >"$T/full"
any() { rm -rf "$T/anyl"; for i in 1 2 3 4; do AD_TARGETS="${1:-$T/anyt}" AD_LEASES="$T/anyl" AD_OWNER=any$i "$AD" lease acquire --any t 2>>"$T/err"; done | sed 's/ for.*//' | paste -sd,; }
check "--any takes the local slots first, then the remote ones, never one marked any=no" 'o="$(AD_MEMINFO="$T/roomy" any)"; [ "$o" = "leased local-2,leased local-1,leased farslot" ]'
check "--any passes over a local slot there is no memory to start" '[ "$(AD_MEMINFO="$T/full" any)" = "leased farslot" ]'
# quiet=yes: python3 on the far host stands in for host-busy.py and says $AT_WORK.
printf '#!/usr/bin/env bash\n[ "$*" = "-I -" ] || exec /usr/bin/python3 "$@"\ncat >/dev/null; echo asked >>"$T/calls"; [ -z "${AT_WORK:-}" ] || printf "%%b\\n" "$AT_WORK"; exit ${BUSY_RC:-0}\n' >"$T/far/python3"; chmod +x "$T/far/python3"
printf 'pc1 10.0.1.2:5555 via=farhost start=a stop=b quiet=yes name=pc-1\npc2 10.0.1.3:5555 via=farhost start=a stop=b quiet=yes\nnapping 10.0.1.4:5555 via=asleep start=a stop=b quiet=yes\n' >"$T/quiet"
q() { AD_TARGETS="$T/quiet" AD_LEASES="$T/quietl" "$AD" "$@"; }
check "a computer at work on something else is not leased, by name" '! AT_WORK="python uses 5 cores\nan agent" q -s pc1 lease acquire t 2>"$T/err" && grep -q "pc-1 is not to be leased now, its computer is in use: python uses 5 cores; an agent" "$T/err"'
check "nor by --any, which asks it once" 'rm -f "$T/err"; [ -z "$(AT_WORK=x AD_MEMINFO="$T/full" any "$T/quiet")" ] && [ "$(grep -c asked "$T/calls")" = 4 ] && grep -q "its computer is in use: x" "$T/err"'
check "nor when its load cannot be read" '! BUSY_RC=1 q -s pc1 lease acquire t 2>"$T/err" && grep -q "could not be read" "$T/err"'
check "the user's yes leases it all the same" 'AT_WORK=x AD_YES=1 q -s pc2 lease acquire t | grep -q "leased pc2"'
check "at rest it is leased, and its holder extends the lease whatever runs there" 'q -s pc1 lease acquire t | grep -q "leased pc-1" && AT_WORK=x q -s pc1 lease acquire t | grep -q "leased pc-1"'
check "one that sleeps is not at work" 'q -s napping lease acquire t | grep -q "leased napping"'
check "a name is taken in any spelling, and the id with it" 'for n in "PC 1" pc1 pc-1 Pc_1; do q -s "$n" lease release; q -s pc1 lease acquire t; done >"$T/out" && [ "$(grep -c "released pc-1" "$T/out")" = 4 ] && [ -f "$T/quietl/pc1" ] && [ ! -e "$T/quietl/pc-1" ]'
check "the local slots too" 'q -s "Local 2" lease acquire t | grep -q "leased local-2" && [ -f "$T/quietl/emu2" ] && q lease status | grep -q "^local-2 is leased by"'
check "devices shows the name, with the id where the dock reads it" 'q devices 2>/dev/null | grep -qE "^emulators: local-1, id emu \(.*\)  local-2, id emu2 \(.*\)  pc-1, id pc1 \(.*\)  pc2 \("'
check "that one is leased by its name" 'AD_TARGETS="$T/anyt" AD_LEASES="$T/anyl" "$AD" -s byname lease acquire t | grep -q "leased byname"'
check "a host that does not answer names the command that wakes it" '! "$AD" -s sleeper top 2>"$T/err" && grep -q "run .wakeit wake., then try again" "$T/err"'
check "without wake= it suggests ssh" '! "$AD" -s plain top 2>"$T/err" && grep -q "try: ssh asleep true" "$T/err"'
check "devices says how to wake a sleeping slot" '"$AD" devices 2>/dev/null | grep -q "sleeper (unreachable, asleep? wakeit wake, leased)"'
check "ssh gets the keepalives that end a dead shared connection" '"$AD" -s remote top >/dev/null 2>&1; grep "^ssh " "$T/calls" | grep -q "ServerAliveInterval=3 -o ServerAliveCountMax=3"'
check "devices does not call a host asleep when only its adb is broken" '"$AD" devices 2>/dev/null | grep -q "noadb (unreachable, free)"'
check "emu stop on a sleeping host says so" '! "$AD" -s sleeper emu stop 2>"$T/err" && grep -q "run .wakeit wake." "$T/err"'
check "emu start says so when the host drops off during the script" '! "$AD" -s dozer emu start 2>"$T/err" && grep -q "run .wakeit wake." "$T/err"'
check "emu start gives up early when the host drops off during the boot" '! timeout 30 "$AD" -s napper emu start 2>"$T/err" && grep -q "run .wakeit wake." "$T/err"'
# Both local slots are up and were last leased long ago. The one that keeps its installs is left running.
mkdir -p "$T/idle"; : >"$T/none"
printf '#!/usr/bin/env bash\necho "systemctl $*" >>"$T/calls"; [ "$2" != show ] || echo 2020-01-01\n' >"$T/idle/systemctl"
printf '#!/usr/bin/env bash\nexit 1\n' >"$T/idle/pgrep"; chmod +x "$T"/idle/*
check "an idle emu2 is stopped, an idle emu stays up" 'PATH="$T/idle:$PATH" AD_TARGETS="$T/none" AD_LEASES="$T/idlel" "$AD" emu reap >/dev/null; grep -q "stop android-emulator-pool@5556" "$T/calls" && ! grep -q "stop android-emulator$" "$T/calls"'
# The user's ban of an emulator. $T/anyt has the two local slots and farslot.
b() { AD_TARGETS="$T/anyt" AD_LEASES="$T/banl" "$AD" "$@"; }
barred() { ! b "$@" >/dev/null 2>"$T/err" && grep -q "is banned: the user switched it off for agents" "$T/err"; }
check "a session bans only in the user's words, a person at a shell just so" '! b -s farslot ban 2>"$T/err" && grep -q "quote what they said" "$T/err" && [ ! -e "$T/banl/.ban.farslot" ] && AD_OWNER=manual b -s farslot ban | grep -q "^farslot: banned,"'
check "only an emulator" '! AD_LEASES="$T/banl" "$AD" -s phone ban x 2>"$T/err" && grep -q "ban is for an emulator" "$T/err"'
check "a banned one is not leased, and nobody waits for it" 'barred -s farslot lease acquire --wait t'
check "--any passes over it, here and on another host" 'b -s "Local 2" ban "not that one" >/dev/null; o="$(for i in 1 2 3; do AD_MEMINFO="$T/roomy" AD_OWNER=any$i b lease acquire --any t 2>"$T/err"; done)"; [ "$o" = "leased local-1 for 30 min: t" ] && grep -q "local-2: banned by the user" "$T/err"'
check "its lease does not help, not even to look, by name or serial, but it can be given back" 'AD_OWNER=any1 b -s local-1 ban "stop" >/dev/null; for w in "-s local-1 tap 1 2" "-s emulator-5554 top" "-s local-1 emu start" "emu start"; do AD_OWNER=any1 barred $w || break; done; [ "$w" = "emu start" ] && grep -q "(stop)" "$T/err" && ! grep -q "^emulator" "$T/calls" && AD_OWNER=any1 b -s local-1 lease release | grep -q "released local-1"'
check "devices says so, and the raw-adb hook knows the serial" 'b devices 2>/dev/null | grep -q "local-1, id emu (stopped, banned by the user)  local-2.*  farslot (up, banned by the user)" && grep -qx "serial=emulator-5554" "$T/banl/.ban.emu"'
check "with every one banned --any says so at once, whatever it waits for" 'b -s local-1 ban x >/dev/null; b -s local-2 ban x >/dev/null; ! timeout 10 env AD_TARGETS="$T/anyt" AD_LEASES="$T/banl" "$AD" lease acquire --any --wait t 2>"$T/err" && grep -q "banned every emulator" "$T/err"'
check "allowed again it is leased as before" 'b -s farslot allow "go on" | grep -qx "farslot: agents may use it" && b -s farslot lease acquire t | grep -q "leased farslot" && b -s farslot shell true'
printf 'relayslot 10.0.1.2:5555 via=farhost start=a stop=b files=xfer\n' >"$T/relayt"; mkdir -p "$T/banout"
printf 'trap "echo put back >\\"\\$OUT/end.txt\\"; exit 9" TERM\necho going; for i in $(seq 60); do sleep 1; done\n' >"$T/banout/long.sh"
# A wait that ends early (5 s here, 8 for a lease that ends by then), the longer --must, and what the one who waited is told.
w() { AD_TARGETS="$T/anyt" AD_LEASES="$T/waitl" AD_LEASE_WAIT=5 AD_LEASE_MUST="${MUST:-15}" AD_MEMINFO="$T/full" timeout 20 "$T/ad-fast" "$@"; }
ends_in() { sed -i "s/^expires=.*/expires=$(( $(date +%s) + $1 ))/" "$T/waitl/farslot"; }
AD_OWNER=two w -s farslot lease acquire t >/dev/null
check "a wait for a lease that runs on is given up, with what to do instead" '! w -s farslot lease acquire --wait t 2>"$T/err" && grep -q "farslot is leased by two" "$T/err" && grep -q "write the check down as pending" "$T/err"'
check "one for any emulator too" '! w lease acquire --any --wait t 2>"$T/err" && grep -q "no emulator is free" "$T/err" && grep -q "write the check down as pending" "$T/err"'
check "without --wait nobody is told to write anything down" '! w -s farslot lease acquire t 2>"$T/err" && ! grep -q pending "$T/err"'
check "a lease that ends soon is waited for" 'ends_in 7; w lease acquire --any --wait t 2>/dev/null | grep -q "leased farslot"'
check "--must waits past that" 'w -s farslot lease release >/dev/null; AD_OWNER=two w -s farslot lease acquire t >/dev/null; ends_in 10; w -s farslot lease acquire --must t 2>/dev/null | grep -q "leased farslot"'
check "when --must gives up, nothing is left for later: the merge waits" 'w -s farslot lease release >/dev/null; AD_OWNER=two w -s farslot lease acquire t >/dev/null; ! MUST=2 w -s farslot lease acquire --must t 2>"$T/err" && grep -q "don.t merge" "$T/err" && ! grep -q "pending" "$T/err"'
check "a script under way on its host is stopped, and puts things back" 'r() { AD_TARGETS="$T/relayt" AD_LEASES="$T/banl" OUT="$T/banout" "$AD" -s relayslot "$@"; }; r lease acquire t >/dev/null; r there "$T/banout/long.sh" >"$T/said" 2>"$T/err" & p=$!; for i in $(seq 50); do grep -q going "$T/said" && break; sleep 0.2; done; r ban "stop" >/dev/null; wait $p; [ $? = 9 ] && [ "$(cat "$T/banout/end.txt")" = "put back" ] && grep -q "relayslot was banned by the user; stopping" "$T/err"'
check "and one that ends by itself keeps nobody waiting who reads its messages" 'r allow "go" >/dev/null; echo "echo hi" >"$T/banout/short.sh"; { r there "$T/banout/short.sh"; date +%s%N >"$T/ended"; } 2>&1 | cat >"$T/said"; grep -q hi "$T/said" && [ $(( ($(date +%s%N) - $(cat "$T/ended")) / 1000000 )) -lt 1500 ]'
exit $fail
