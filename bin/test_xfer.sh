#!/usr/bin/env bash
# xfer tests against a local folder standing in for the R2 bucket; nothing reaches Cloudflare.
cd "$(dirname "$0")" || exit 1
X="$PWD/xfer"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bucket" "$T/src/dir/sub" "$T/out"
printf '[xfer]\ntype = alias\nremote = %s\n' "$T/bucket" >"$T/conf"
export XFER_CONFIG="$T/conf"
head -c 3000000 /dev/urandom >"$T/src/a.apk"; echo hi >"$T/src/dir/sub/x.txt"
fail=0
ok() { echo "ok   $1"; }
no() { echo "FAIL $1"; fail=1; }
check() { if eval "$2"; then ok "$1"; else no "$1"; fi; }

check "put prints the base name as the key" '[ "$("$X" put "$T/src/a.apk")" = a.apk ]'
check "put --as sets the key" '[ "$("$X" put "$T/src/a.apk" --as drops/b.apk)" = drops/b.apk ]'
check "put takes a folder" '"$X" put "$T/src/dir" >/dev/null && [ -f "$T/bucket/dir/sub/x.txt" ]'
check "ls lists every key" '[ "$("$X" ls | wc -l)" = 3 ]'
check "get --keep leaves the object" '"$X" get a.apk "$T/out" --keep && cmp -s "$T/src/a.apk" "$T/out/a.apk" && [ -f "$T/bucket/a.apk" ]'
check "get a file to a new name deletes it" '"$X" get drops/b.apk "$T/out/c.apk" && cmp -s "$T/src/a.apk" "$T/out/c.apk" && [ ! -e "$T/bucket/drops/b.apk" ]'
check "get a folder keeps its name and deletes it" '"$X" get dir "$T/out" && [ "$(cat "$T/out/dir/sub/x.txt")" = hi ] && [ ! -e "$T/bucket/dir" ]'
check "get with a third argument is refused" '! "$X" get a.apk "$T/out" extra 2>/dev/null && [ -f "$T/bucket/a.apk" ]'
mkdir -p "$T/ro" && chmod 500 "$T/ro"
check "a failed get keeps the object" '! "$X" get a.apk "$T/ro/x" 2>/dev/null && [ -f "$T/bucket/a.apk" ]'
"$X" put "$T/src/dir" >/dev/null
check "a failed folder get keeps the folder" '! "$X" get dir "$T/ro" 2>/dev/null && [ -f "$T/bucket/dir/sub/x.txt" ]'
"$X" rm dir
check "get of a missing key fails" '! "$X" get nope "$T/out" 2>/dev/null'
"$X" put "$T/src/a.apk" --as drops/b.apk >/dev/null; "$X" put "$T/src/dir" >/dev/null
check "rm deletes a file and a folder" '"$X" rm drops/b.apk dir && [ "$("$X" ls | wc -l)" = 1 ]'
check "--as with two paths is refused" '! "$X" put "$T/src/a.apk" "$T/src/a.apk" --as k 2>/dev/null'
check "a missing config says how to set up" 'XFER_CONFIG="$T/none" "$X" ls 2>&1 | grep -q "xfer setup"'
check "rm of an empty key is refused" '! "$X" rm "" 2>/dev/null && [ -f "$T/bucket/a.apk" ]'
for k in drops/.. // /. ./. drops/./.. a.apk/; do
  check "rm of '$k' is refused" '! "$X" rm "$k" 2>/dev/null && [ -f "$T/bucket/a.apk" ]'
done
check "rm of / is refused" '! "$X" rm / 2>/dev/null && [ -f "$T/bucket/a.apk" ]'
"$X" put "$T/src/a.apk" --as "odd[1].apk" >/dev/null
check "a key with [ ] is a file, not a folder" '"$X" get "odd[1].apk" "$T/out" && cmp -s "$T/src/a.apk" "$T/out/odd[1].apk" && [ "$("$X" ls | wc -l)" = 1 ]'
check "url --put without R2 keys says so" '"$X" url k 10m --put 2>&1 | grep -q "no R2 keys"'
printf '[r2]\nendpoint = https://abc123.r2.cloudflarestorage.com\naccess_key_id = AK\nsecret_access_key = SEKRET\nregion = auto\n[xfer]\ntype = alias\nremote = r2:bk\n' >"$T/keys"
U="$(XFER_CONFIG="$T/keys" "$X" url "drops/a b.mp4" 10m --put)"
check "url --put signs an upload link for the key" '[[ "$U" == "https://abc123.r2.cloudflarestorage.com/bk/drops/a%20b.mp4?"*"X-Amz-Expires=600"*"X-Amz-Signature="* ]]'
check "the link does not carry the secret" '[[ "$U" != *SEKRET* ]]'
check "a bad expiry is refused" '! XFER_CONFIG="$T/keys" "$X" url k 30d --put 2>/dev/null'
exit $fail
