#!/bin/sh
# UserPromptSubmit hook: the Gradle builds of this session that failed since the last prompt, each once.
# The prompt that says a background command ended gives the command's own exit status, and that is 0 when
# something after the build went well. bin/gradle-slot writes the notes; no note, no output.
dir="$(dirname "${GRADLE_SLOT_LOG:-${XDG_STATE_HOME:-$HOME/.local/state}/gradle-slots/jobs.tsv}")/failed"
[ -d "$dir" ] || exit 0
id="$(sed -n 's/.*"session_id" *: *"\([A-Za-z0-9_-]*\)".*/\1/p' | head -1)"
[ -n "$id" ] && [ -s "$dir/$id" ] || exit 0
# Moved first: a build that ends now starts a new note.
mv "$dir/$id" "$dir/$id.$$" 2>/dev/null || exit 0
echo "Gradle builds of this session that FAILED since the last message (whatever their command's exit status says):"
n="$(wc -l < "$dir/$id.$$")"
[ "$n" -le 20 ] || echo "($((n - 20)) older ones are left out)"
tail -20 "$dir/$id.$$"
rm -f "$dir/$id.$$"
