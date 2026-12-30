# Retro: termux-launcher, 2026-12-30

Session `be3a3e91-fad7-4ded-89b5-5ffbd0ab8a8b`, project termux-launcher. The work it looks back on: one
notice and one card for every proposed category change in the app drawer, built, reviewed and merged the
same day, about 150 tool calls. The user took up findings 1, 2 and 5. Findings 3 and 4 have no answer yet
and stay open.

The user had removed termux-launcher's `AGENTS.md` and `docs/agents/` the day before, for "a more vanilla
agent behavior". So each change is a script, a check or a removal, and none is new instruction text.

## 1. Test servers outlived the session that started them (automated checks)

- **Evidence:** the clean-up printed "stand-in stopped", while two servers went on for two hours, one on the
  Tailscale address. `(cd DIR && nohup server & echo $!)` saves the number of a wrapper shell, and killing
  that leaves the server (reproduced). Another session's server was up for 22 hours, long after its session.
- **Change:** `hooks/stop-servers.py`, a SessionEnd hook, stops the servers the session started from its
  scratch folder and names them to the user. On in two of the five profiles.
- **What the review added:** the first version would have stopped the shared adb server when a session had
  started it from a scratch folder. The folder counts for scripts only now; adb, Gradle and agent-browser stay.
- **Limits:** not tried on `/clear` and `/resume`. A session that ends without its hook leaves its servers.
- **Status:** accepted, merged as `bf17e94`.

## 2. `ad` dropped words it did not know, and acted (tool economy)

- **Evidence:** `ad tap "Don't move" --dry`, meant as a dry run, pressed the button and turned every move down.
  `ad tap "Claude"` hit an app icon behind the card, not the card's row: both are in one window, and the first
  match wins.
- **Change:** `tap`, `long` and `pinch` refuse an unknown word; `tap` and `long` name up to three other places
  with the same text.
- **What the review added:** the other commands that act did the same: `ad clear PKG --dry` cleared. One table
  now checks the number of words for all of them.
- **Status:** accepted, merged as `bf17e94`.

## 3. Nothing keeps the old dialog style from coming back (automated checks)

- **Evidence:** the card the user called outdated was a plain Material dialog. 16 files outside Settings build
  one (`new MaterialAlertDialogBuilder` or `AlertDialog.Builder` under `app/src/main/java`), and no test found
  limits them. Finding out which card style is current took eight reads, about 15% of the session's tool output.
- **Proposed change:** a source test in termux-launcher with a list of today's uses that can only shrink, as
  `UnusedCodeTest` has. A new one fails, and the message names `ConfirmCard`. Which of the 16 should change was
  not looked at.
- **Status:** offered, no answer; open.

## 4. The memory index is the largest project text a session loads (AGENTS.md)

- **Evidence:** termux-launcher's `MEMORY.md` is about 18 KB and loads in every session; the `AGENTS.md` that was
  removed was 11 KB.
- **Proposed change:** a list of entries to cut, for the user's yes before anything goes. They passed on trimming
  it on 12-27; new since then is that `AGENTS.md` is gone.
- **Status:** offered, no answer; open.

## 5. Notes pointed at the removed files (no-ops)

- **Evidence:** nine memory notes named `docs/agents/` or `AGENTS.md`.
- **Change:** the pointers went, and the facts five of them stood for are in the notes now.
- **Correction:** the retro also named the `android-control` skill and the `device-checker` agent. Their pointer to
  `docs/agents/device-map.md` stays: three other apps have that file.
- **Status:** accepted, applied.
