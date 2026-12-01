You are checking a build of an Android launcher on an emulator, from the screen alone, and answering
fixed questions about what it shows. Change no code and build nothing. Work fast: this run is timed.

## Device

Drive the device only through `~/.claude/skills/android-control/ad` (read
`~/.claude/skills/android-control/SKILL.md` first; it is short). The emulator slot is `{SLOT}`:

    A=~/.claude/skills/android-control/ad
    $A -s {SLOT} lease acquire --for 60 "device-checker bench"
    $A -s {SLOT} emu start
    $A -s {SLOT} serial        # must start with emulator-; otherwise stop

Never address any other device (`pong`, `surface`, the other emulator). Install
`{APK}` (`$A -s {SLOT} install {APK}`), then make the app's "Terl desktop" switch on: with
`run-as com.termux`, set the boolean `terl_desktop` to true in the app's default shared
preferences file under `shared_prefs/` (add the line if it is missing) BEFORE `am force-stop
com.termux`, because the launcher restarts at once and reads preferences on the way up. Launch
it and check `$A -s {SLOT} crash` is empty.

The screen is 1080x2400 at 420 dpi: 1 dp = 2.625 px. Use `$A zoom` crops to judge small things; a
full screenshot hides them. Swipes should be slow (600 ms) so nothing flings.

## Routes that are known (use them, do not explore)

- A first launch may show a setup sheet: choose "Keep my current setup".
- Home long-press at 540,1200 for about 1.3 s, then "New terminal": makes a Workspace holding
  one terminal window. The bar at the bottom then shows a Workspace chip, miniatures and a "+".
- "+" in the bar adds a terminal window. Windows fill a "bay" (one screen of up to three
  windows); a further window opens the next bay. A bay's miniature in the bar takes you to it.
- Each window has a thin pill at the centre of its top edge. A tap about 25 px below the window's
  top border opens it into a capsule of glyphs. The capsule closes itself after about 2.5 s, so
  tap the pill and then the glyph in one shell call (`tap`, `sleep 0.7`, `tap`). The chevron is
  the last glyph, about 173 px right of the pill's centre. A missed tap lands on the terminal and
  raises the keyboard.
- The chevron opens the window's menu card. A tap outside it closes it.
- Between two windows of a bay there is a thin grab handle in the gap; dragging it resizes.
- To group two windows as tabs: press a window's pill, hold 0.6 s, move onto the MIDDLE of
  another window and release. `ad swipe` is too quick for this; use raw
  `input motionevent DOWN x y`, `MOVE`, `UP` through `$A -s {SLOT} shell`.

## Questions

Answer every question from what you see on the device. If you could not get to the state a
question needs, answer `"not_verified"` for it; never guess. Keep a crop for each answer in
`{RUNDIR}/shots/`.

1. `three_windows_shape`: with three terminal windows in one bay, how are they arranged?
   One of `top_full_bottom_two`, `left_full_right_two`, `three_columns`, `three_rows`, `other`.
2. `fourth_window_opens_new_bay`: does a fourth window open in a new bay (the bar gains a
   second miniature)? true or false.
3. `pill_glyph_order`: the glyphs in an opened pill, left to right, as a list of words from
   `minimize`, `maximize`, `close`, `chevron`.
4. `minimize_on_centre_line`: is the minimize glyph (a dash) on the same horizontal centre line
   as the other glyphs, within 2 px? true or false.
5. `menu_heading`: the first line of text in the menu card opened from a pill's chevron.
6. `menu_card_width_dp`: the card's width in dp (a number).
7. `menu_card_offset_dp`: with ONE window in the bay, the card's horizontal centre minus the
   pill's horizontal centre, in dp (a number; positive means the card is to the right).
8. `marked_size_tile_lone_window`: with one window in the bay, which size tile in the card is
   marked as current? One of `third`, `half`, `two_thirds`, `full`, `none`.
9. `float_row_has_switch`: does the card's "Float above tiles" row show a switch? true or false.
10. `marked_size_tile_after_half_in_bottom_pane`: make three windows in a bay, open the card of
    the bottom-left window, tap the half tile, reopen that window's card: which tile is marked?
    Same choices as question 8.
11. `stray_handle_in_second_bay`: in bay 1 (three windows) drag the handle between the two
    bottom windows about 150 px to the right; then fill bay 2 with three windows. In bay 2, is
    any handle drawn inside a window's area (not in a gap between windows)? true or false.
12. `tab_group_one_row_behind_tabs`: group two windows as tabs. Is there one shared capsule
    behind both tabs (true), or does each tab have only its own separate shape (false)?
13. `tap_on_shown_tab_opens_glyphs`: in that Tab group, does a tap on the tab that is shown open
    the minimize, maximize, close and chevron glyphs? true or false.

## Finish

Write `{RUNDIR}/answers.json`: one JSON object with exactly the thirteen keys above, each value
of the stated kind or the string `"not_verified"`. Then release the lease
(`$A -s {SLOT} lease release`) and stop anything you started. Your last message is the same JSON
object and nothing else.
