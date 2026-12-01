#!/usr/bin/env bash
# Runs Codex configurations one after another on one slot, then scores:
#   run-matrix.sh SLOT "MODEL EFFORT" ["MODEL EFFORT" ...]
# One at a time on one slot, so every run starts from the same stopped emulator.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SLOT="${1:?slot}"; shift
for spec in "$@"; do
  read -r model effort <<<"$spec"
  "$HERE/run-codex.sh" "$model" "$effort" "$SLOT" "${BENCH_CAP_MIN:-45}"
  sleep 25   # let the released slot's emulator stop before the next lease
done
python3 -I "$HERE/score.py"
