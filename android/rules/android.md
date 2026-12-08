---
paths:
  - "**/AndroidManifest.xml"
  - "**/src/main/res/**"
  - "**/src/androidTest/**"
  - "**/app/build.gradle"
  - "**/app/build.gradle.kts"
---

# Android add-on to CLAUDE.md

Loaded when a session reads or edits an Android project file (the paths above). It adds to
CLAUDE.md; it does not replace it.

- `device-checker` (Sonnet) runs batched functional checks on a device from a user-facing summary
  of the change. About 8 items per run; name the surface to look at. It never edits code. Use it
  after a change is merged and built, or for a batch of owed checks.
- Tagged logging: when a runtime cause can't be pinned, commit temporary logging under one tag,
  build and install that branch, reproduce once, and capture with `adb logcat -s <tag>`. Revert
  the logging before the merge.
- A real device is the truth for layout and motion. Emulators differ in width, font scale,
  wallpaper and permissions, so an emulator pass is a claim, not proof.
- When the user has allowed their device for a piece of work, a build goes on it after each step
  they could try, not only at the end.
