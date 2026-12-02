# Asset brief template

Copy this file, fill every section, and pass it to `cx asset <worktree> <brief.md>`. Codex has no
memory of this session: anything not written here does not exist for it.

## Goal
What the asset is and where it appears in the product (screen, state, size on screen).

## Outputs
Every file to produce: exact path in the worktree, format, pixel size, and each variant
(density buckets, light/dark, states). One line per file.

## Style anchors
Existing files in the repo to match (paths), and the exact colours as hex values. Say what to keep
(stroke weight, corner radius, palette) and what must differ.

## Prompt for manual generation
Only for `cx asset --manual` (the user pastes it into chatgpt.com and downloads the result). One
self-contained paragraph, no reference to this repo or session: the subject; the style in words and
the exact hex colours; the background (plain, transparent-look, colour); aspect ratio and pixel
size; and "no text, letters or logos in the image" unless text is asked for. Always keep this
section, also for Codex runs: it is the fallback prompt when Codex is out.
It is also what `cx image` sends to NanoGPT (free, 100 images a day, and used automatically when
Codex is out). Pick the model by job and say it here: `qwen-image` (default: icons, glyphs, anything
with readable text), `hidream` (detailed, photorealistic scenes), `chroma` (vibrant, stylized
artwork), `z-image-turbo` (fast photorealistic results).

## Method
- Raster art: generate the image, then resize to each size with PIL or `magick`.
- Vector: when the project uses SVG or Android vector drawables, write them by hand; no traced bitmaps.
- GIF: render frames, then assemble with ffmpeg `palettegen` and `paletteuse`.

## Constraints
Size budget in KB, no text baked into images, licence, transparency, anything it must not touch.

## Finish
Commit the files on the current branch with a clear message. Do not push.
Report every file with its size in bytes and its pixel dimensions.
