# Inside a herdr-core (hc) terminal, terminal-browser cannot find a pane to split. herdr-tb
# (herdr-nightglass, tools/herdr-tb) answers terminal-browser's terminal socket API and places
# the browser beside the caller; systemd/herdr-tb.service keeps it running.
# PIXEL_SKIP_GRAPHICS_CHECK: hc does not answer the Kitty graphics query, so without it
# terminal-browser exits with "Unsupported terminal" although every client draws Kitty graphics.
if set -q HC_TERMINAL_ID
    set -gx TERMINAL_BROWSER_TERMINAL_SOCKET $XDG_RUNTIME_DIR/herdr-tb.sock
    set -gx PIXEL_SKIP_GRAPHICS_CHECK 1
end
