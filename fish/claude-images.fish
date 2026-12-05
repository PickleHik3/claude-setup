# Inside a herdr-core (hc) terminal Claude Code's startup image query goes unanswered, so it turns
# pictures off although every client here draws them (the Termux fork, kitty, the herdr app).
# This turns them on for a Claude Code started from an hc shell (mods/grill-view draws them).
if set -q HC_TERMINAL_SOCKET; or set -q HC_TERMINAL_ID
    set -gx CLAUDE_CODE_FORCE_TERMINAL_IMAGES 1
end
