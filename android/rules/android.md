---
paths:
  - "**/AndroidManifest.xml"
  - "**/src/main/res/**"
  - "**/src/androidTest/**"
  - "**/app/build.gradle"
  - "**/app/build.gradle.kts"
---

# Android

- A real device is the truth for layout and motion; an emulator pass is a claim, not proof.
- When a runtime cause can't be pinned from the code, add temporary logging under one tag,
  reproduce once, read it with `adb logcat -s <tag>`, and remove the logging before the merge.
