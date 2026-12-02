Fix before merging: the default cutoff can collect personal images from before the request, and pong does not enforce the exact cutoff remotely. This was a read-only review; builds, tests, and live SSH or adb behavior were not verified.

Full review comments:

- [P1] Use requested_at without a grace period — /repo/bin/cx:471-471
  The default cutoff subtracts 60 seconds from `requested_at`. If a personal image was downloaded 30 seconds before the request, `collect` can print and copy it, even if the user has not generated the requested image yet.

- [P1] Apply the exact cutoff on pong before emitting paths — /repo/bin/cx:435-440
  Pong uses a rounded `-mmin` window with two extra minutes and applies the actual timestamp comparison only after adb returns the filenames. Even with an explicit `--since`, pre-cutoff names can leave the phone. The brief requires the remote side to filter them out before emitting any paths.

- [P1] Resolve and connect to pong on a cold adb server — /repo/bin/cx:423-429
  `adb -s` selects an existing transport; it does not connect to the phone. This code assumes `phone:5555` is already registered under that exact serial, while the existing `ad` helper resolves named targets to an IP-based serial. A reachable pong is therefore reported as unreachable on a fresh adb server or when connected through the existing helper.

- [P2] Keep results from accessible directories on pong — /repo/bin/cx:438-446
  `list_source` raises on the first failed directory scan and discards any results already found. If `/sdcard/Pictures` is missing or inaccessible, the command never checks `/sdcard/Download`; if Download fails, it throws away valid Pictures results. Report the directory failure and continue scanning the other configured root.

- [P2] Continue collecting when a transfer times out — /repo/bin/cx:495-499
  `source_run` raises `subprocess.TimeoutExpired`, but the copy loop only catches `OSError`. If a host lists its images successfully and then stalls during transfer, collection aborts with a traceback instead of reporting the failed transfer and continuing with the remaining candidates.

- [P2] Return failure when no image was copied — /repo/bin/cx:500-502
  The final return is unconditional. If every listed image disappears or becomes unreadable before transfer, `collect` reports copy errors but exits successfully even though it collected nothing.

- [P2] Prevent same-name images from overwriting each other — /repo/bin/cx:493-496
  The destination name includes only the source and basename. If two Pictures subdirectories on pong contain a recent `image.png` and `--count` includes both, the older file is copied second and overwrites the newer one. The command reports two copies but retains only the older image.

- [P3] Quote the output directory in the printed collect command — /repo/bin/cx:369-369
  The printed next step is not ready to paste when `--out` contains spaces: the shell splits the directory into separate arguments and `cx collect` rejects them.