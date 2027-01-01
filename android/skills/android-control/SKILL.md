---
name: android-control
description: "Drives an Android device (a phone or tablet over Tailscale, the emulator pool, any adb device) like a user, through `ad`: fast adb steps (tap, type, wait, look, user conditions, logs), emulator boot, auto-connect by name, and goal-level checks handed to the `device-checker` subagent. Use when the user asks to run, test or drive an Android app or device, install an APK or a build on a device, move a recording, log or other file to or from one, reproduce an Android bug, check or review an app's UI, verify a UI change before they look at it (clipped pills, rough edges, polish), or take an Android screenshot or recording. Don't use for questions about adb or Android development that don't touch a device."
---

# android-control

`ad` is fast adb with no LLM. To hand over a whole device-level goal ("open Settings, report whether
Dark theme is on"), spawn the `device-checker` subagent.

```bash
A=~/.claude/skills/android-control/ad
$A devices                # connected devices, named targets, each emulator: up or stopped, leased or free
$A -s NAME status         # model, Android/API, ABI, screen, battery
$A help                   # every subcommand
```

Words: a **target** is a name `-s` takes; a **slot** is an emulator, here or on another host; a
**lease** is one session's turn on a target; a target is **relayed** when only Tailscale's relay
reaches it. `phone` and `tablet` below stand for your own target names.

## 1. Pick the device

`-s TARGET` comes first on every call. A device the request names is the one to use; otherwise the check
decides, and the first free one in its row is yours:

| The check | Device |
|---|---|
| How glass, blur, a Shader or a Video wallpaper looks at rest: needs a graphics chip | **HP office** `hp-office`, then **Omen 1** `omen-1`, **Omen 2** `omen-2` |
| Linux apps with windows, proot-distro, AI models that run on the device | **Omen 1**, **Omen 2** |
| Performance, frame times, smoothness, agentic features, glass while it moves, arm64 programs, whatever has to hold on a real user's phone | **HTC** `htc`. When it is leased, `--wait`: no emulator can stand in. When that gives up, the check is left pending |
| How a screen looks, where smoothness does not matter | `$A lease acquire --any "purpose"`: **Local 2** `local-2`, **Local 1** `local-1`, then **HP office** `hp-office`, then **Omen 1** `omen-1`, **Omen 2** `omen-2` |
| What only the user's own phone has or can settle | **Pong** `pong`, on their word (section 2) |

Call them by these names when you write to the user. `-s` takes a name in any spelling (`"Omen 1"`, `omen1`), and
the device's id, which `$A devices` shows beside it and some scripts still use. What each one is:

- **HTC**, the agents' own phone: arm64, Android 15, a real GPU. Read `~/.config/ad/hub.md` before you
  drive it.
- **Local 1** and **Local 2**: Android 16, 1080x2400 at 420 dpi, x86_64 (arm64 apps run
  translated), rendered on the CPU. `local-1` keeps installs and settings between boots and resumes in
  about 30 s on the screen it was left on, so press `home` first; `local-2` is read-only, resets when stopped and boots in about 90 s.
- **HP office, Omen 1, Omen 2**, remote slots: a targets line with `via=`, `start=` and `stop=`. Used like the
  local ones, with a real GPU.
  Install to one, and to a relayed phone, with `$A -s NAME install`: Gradle's own install cannot reach
  a remote slot and crawls over the relay to a phone.
- Any other named target from `~/.config/ad/targets` (fields: `targets.example`), an exact serial, or a unique
  piece of the model name.

**Omen is the user's desktop, and other agents work on it.** Before a lease `ad` looks at its load; when somebody's
work is running there it refuses and says what it saw. Take another device, or `--wait`; `AD_YES=1` before the lease
is for when the user says to use it all the same. When Omen sleeps, `$A devices` shows it as unreachable:
`omen-power wake` wakes it (about 30 s). It refuses outside the user's working hours; then ask the user, and add
`--force` only on their word. `--any` skips a sleeping host.

A slot whose targets line says `any=no` is left out of `--any`: lease it by name, only when the user allows it. The
slots that exist are all there are; never create another emulator. When every one is leased, add `--wait`. It gives
up after about 5 minutes, or 8 when a lease ends by then: write the check down as pending, as its message says,
and go on with your work. Run the wait in the background and work on meanwhile; in the foreground it needs
`timeout: 600000`, or the call ends before the message comes. `--must` waits up to 30 minutes, in the background, only for
a check the merge can't go without: one for lost data or settings, or an app that does not start. When that gives up
too, don't merge; tell the user.
Never start Waydroid on this host: next to the emulator it panicked the kernel twice.

**Lease before you change anything.** Sessions from every account share these devices.

```bash
$A -s local-1 lease acquire "verify palette chips"   # --wait to queue for about 5 min, --for MIN (default 30)
$A -s local-1 emu start                              # at once when it is already up
$A -s local-1 lease release                          # when done; never stop the slot to finish
```

Looking (`top`, `ui`, `find`, `wait`, `shot`, `zoom`, `record`, `logcat`, `crash`) needs no lease; raw
`adb` and `shell` always do. Subagents share their session's lease, so two parallel checks take a slot
each. After its lease `local-1` stays up, and `local-2` does for 30 minutes, so one you lease may hold the
last driver's installs and settings; for a clean `local-2`, `emu stop` it first. After a long pause `ad` may
refuse one command and say the slot was reset or driven by someone else: reinstall and redo the setup
before carrying on, and don't report anything from before the gap as still true.

Every agent shares the adb server on port 5037; keep `ANDROID_ADB_SERVER_PORT` unset.

## 2. Whose device it is

- **HTC** belongs to the agents: under a lease, use it as a user would and as freely as an emulator, with no
  question first, wiping an app included, except those named in its `keep=`: the ones it is reached through, and the
  launcher (`com.termux`), which holds an API key the user put there for agents. Install over the top there, and do a clean
  first run on an emulator. On its Online model page, another service, another server's address, an emptied key or
  Remove erases the key: `hub.md` says how to try another model without that, and how to put the key back.
  Sessions on Omen use it without a lease, so `top` first.
- **A personal phone** (Pong) holds the user's accounts, messages and settings. Do only what was asked;
  accounts, payments, messages and contacts are the user's to touch, never yours.
  Never wipe an app there: `ad` refuses `install --fresh`, `clear`, and a raw `uninstall` or
  `pm clear` on anything but an emulator or a target marked `wipe=ok`, and the refusal is not yours to get around. Ask
  before you change `night`, `font`, `locale`, `airplane`, `size` or `density`, and restore what you
  changed. Note `$A -s NAME top` first and leave the same app in front. A locked screen is the
  user's to unlock.
  A phone whose targets line has `front=PKG` takes input, screenshots, `ui` and `find` only while that
  app is in front and no alarm or call is there: `ad` looks right before each one and refuses otherwise. A
  recording is checked at its start only, so keep it short. Several touches in a row go through `$A play`: it
  looks before each, and stops when somebody touches the phone. A script of your own on the phone sends its
  touches into whatever is there. A refusal means someone
  may be using the phone: stop and ask. `AD_ANYWHERE=1` before one command is for a screen the user
  agreed to, such as a permission dialog or a wake-up.
  `$A -s NAME word` shows what the user last said about it, for every session until they say otherwise.
  Record it as they say it: `word free "their words"` when they give the phone in general ("it's free"),
  never for a yes to one check, which covers that check only (after a `busy`: `AD_YES=1` before each of its commands); `word busy "their words"` when they want it
  back. `free` means a check needs no new question (an install, or a force-stop that ends their work,
  still does). `busy` refuses leases, pictures and every change, for the lease's holder too, and raw `adb`. With no
  word you ask, saying what the check is and why an emulator can't show it.
- **A test tablet** may run an experimental OS: separate its glitches from app bugs.
- **A banned emulator**: the user can switch any emulator off for agents, from the device list in Herdr. `ad` then
  refuses it to every session, the lease's holder and `--wait` included, `--any` passes over it, and `$A devices` says
  `banned by the user`. Take another device, or ask. A `there` script running on Omen is stopped; on the other slots
  it runs on with each of its `ad` calls refused, so stop it yourself. Release the lease if you held it. `$A -s NAME ban "their words"` and `$A -s NAME allow "their words"` are for when the user tells you to in
  chat, never your own decision.
- **Emulators** hold no user data, so destructive steps go there: first runs, cleared data, airplane
  mode, odd sizes. Others share them, so restore what you change.

Run `$A top` before you act on any device: when something other than the launcher or your own app is
in front, someone is mid-flow, so ask.

## 3. Drive, then verify

**The app's map.** Look for `docs/agents/device-map.md` in the app's repository first: the package,
how to build and install, how to reach each screen. Exploring is what makes a check slow. If the map
was wrong or missing a step, end your report with the lines it should gain.

**A goal** where only the end state matters goes to `device-checker`: name the end state, the device
and the build, and "do not change anything" for a read-only question. Leave the route to it.

**Steps**, when the exact path matters:

- `$A tap "Sign in"` matches text, desc or id and prefers a clickable node; `$A tap 300 640` taps a
  point; `$A long ...` long-presses. After anything that opens a screen, use
  `$A tap "Next" --wait 10`: it taps once the text is there.
- `$A wait "Done" 20` returns when the text is on screen, `--gone` when it has left, `$A wait --still`
  when the app has stopped drawing. Use them instead of `sleep` and instead of a loop of your own.
- `$A type "hello"` is ASCII only. In a terminal, send one word per call with `$A key SPACE` between.
  The emulator drops a letter now and then: read the field back before `$A key ENTER`.
- `$A swipe up|down|left|right`, or `$A swipe X1 Y1 X2 Y2 MS`; 600 ms or more drags a slider without
  a fling. `$A back`, `$A home`, `$A launch PKG`, `$A open "myapp://path"`.
- `$A pinch out "Map"`, and `$A fingers MS x,y:x,y x,y:x,y` for any other multi-finger gesture (one
  path per finger).
- `$A play FILE` (or `-` for stdin) plays a gesture script on the device with exact timing, for motion you film
  or trace. One step a line: `tap X Y`, `hold X Y MS`, `swipe X1 Y1 X2 Y2 MS` (lifts at speed: a fling),
  `down X Y`, `move X Y MS [flat]` (eased unless `flat`), `up`, `key BACK`, `wait MS`, and `mark NAME`, which
  prints the time and names it in a system trace. A key needs a `wait` before the next touch. On a personal
  phone a touch comes up to half a second late when the wait before it is shorter than that.

**On a relayed slot** (`omen-1`, `omen-2`) every single call crosses the relay and takes a second or more. Put the steps in
one script and run it there: `there` sends it with the files it names, runs it on the slot's own host, and what
it writes comes back to the same paths.

```bash
OUT=$S/shots $A -s omen-1 there $S/check.sh arg        # or `there - <<'E' ... E` for a script typed here
```

- The script has bash, `ad`, Python, ImageMagick and ffmpeg, your exported variables, `$AD`, `$SLOT` and `$OUT`.
  Its home holds only what was sent; git, Gradle, `apk-store`, `xfer` and ssh are not there, so settle those before
  (`APK=$(apk-store get REF) $A -s omen-1 there ...` sends that APK). `--with PATH` adds a file it could not
  guess, or a folder with what is in it (a folder it only names goes empty); it says what it left out.
  Pictures already in `$OUT` stay here: the script may move, copy, clear or write over them, but not look into them.
- Stopped half way, the script gets a TERM: a `trap` can put back what it set.
- On any other slot the same line runs the script here. A project's own driver may do all this by itself.

**Verify.** A step is done when `ad` shows the end state. Read text for facts and a picture for looks:
a picture costs far more to read.

- `$A top` names the focused activity; `$A find "Sign in"` the matching nodes; `$A ui` the whole tree
  (text, desc, id, flags, centre `@x,y`).
- Whatever reads the screen by text (`ui`, `find`, `wait`, `tap TEXT`, `zoom`…) keeps a small reader on the
  device for 15 s. Run `$A reader-stop` before a raw `uiautomator` command or an instrumentation test, which
  cannot connect beside it; `AD_READER=0` turns it off.
- `$A shot out.png` is the full screen. A reader shrinks it, which hides 1-2 px defects.
- `$A zoom "Sign in" out.png` crops one element (text, id or `X1,Y1,X2,Y2`; `--all` for every match)
  and enlarges it so each device pixel shows: this is how you see clipping and misalignment.
- `$A frames 3 out/dir -- tap "Expand"` records while the action runs and saves each distinct frame
  plus `sheet.png`. `$A record 10 out.mp4` records the screen.
- `$A sheet out.png DIR` puts a folder's pictures side by side, with their names. `$A pair OLDDIR NEWDIR` says
  which pictures of the same name differ, how much and where, and shows both in `NEWDIR/pair.png`. A clock
  differs by itself.

If a dump fails mid-animation, retry once, or note `$A anim`, run `$A anim 0`, and restore it.

## 4. Visual review

The tree confirms what is on the screen, not how it looks, and the user keeps finding defects agents
called "verified". When you check a UI change, `zoom` the changed element and the sibling it should
match. A small tweak needs one zoom. A new or reworked screen also gets light, dark and large font,
and motion frames when it moves: steps and checklist in
[references/visual-review.md](references/visual-review.md).

A static change to a plain View screen can be rendered first with the project's Roborazzi tests
(`@GraphicsMode(NATIVE)`), in seconds and without a device. Glass, blur, shaders, wallpaper, the
keyboard, gestures, motion and the final look still need a device.

## 5. Apps, files, logs

- **Install:** `$A install app.apk` keeps the app's data; `--fresh` (emulators, and `htc` for apps not in its `keep=`) uninstalls first so
  the first run shows. Then launch it and check `$A crash`. Phones are usually arm64.
- **An older version, to compare with:** don't check it out and build it. `apk-store get COMMIT` prints the
  path of the APK already built from that commit (`--abi arm64-v8a` for a phone, `--type staging`), and
  `$A install "$(apk-store get v2-redesign^1)"` swaps it in with the app's data kept. When it has none, it
  names the nearest one; build only if that will not do, and the build is then stored for the next session.
  Keep a patched or signed build others may want with `apk-store put FILE NAME`, not in your scratchpad.
- **Files:** `$A adb push FILE PATH` and `$A adb pull PATH FILE`. On a relayed target, large files go
  through Cloudflare R2 by themselves, both ways (installs, pushes, pulls, screenshots, recordings,
  logs), so don't upload by hand or shrink a recording first. Pack a folder into one file. `xfer` must
  work here (`xfer ls`); a phone's install also needs its Termux's ssh server (`drop=`).
- **Logs:** `$A logclear` before the repro, `$A logcat PKG` after it: it prints the last 300 lines and
  ends. `--out FILE` saves everything, `--lines N` prints more, `--follow` streams until you stop it.
  `$A crash` shows the last crash. More in [references/debugging.md](references/debugging.md).
- **A restart** (emulators): `$A reboot` shuts Android down properly, so apps hear it; `$A reboot --forced`
  cuts it off as a freeze does, with nothing saved first. Both return when apps can start again.
- **User conditions** (dark, large font, Arabic RTL, offline, permissions, process death, other screen
  sizes): [references/user-emulation.md](references/user-emulation.md).
- **Inside the app:** `$A runas PKG "command"` runs as a debuggable app, in its data folder. An app's
  map can name an env prefix for `AD_RUNAS_PRELUDE`.

## 6. Finish clean, then report

Stop everything you started (`--follow` logs, recordings, background shells), restore settings and
release the lease. Give the user the device, the `ad` commands to replay it, what the screen showed at
the end with paths to the pictures, and any log lines that matter.
