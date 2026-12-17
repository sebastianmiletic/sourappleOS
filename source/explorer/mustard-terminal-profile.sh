# Mustard Terminal and Codex tool calls use login shells, which reset PATH.
if { [ "${IS_MUTERM:-0}" = 1 ] || [ "${SOURAPPLE_CODEX:-0}" = 1 ]; } &&
   [ -x /opt/sourapple/terminal-bin/codex ]; then
    export PATH="/opt/sourapple/terminal-bin:/usr/local/bin:$PATH"
fi

# The firmware provides en_US.utf8. Codex may pass C.UTF-8 to its tools.
if [ "${SOURAPPLE_CODEX:-0}" = 1 ] && [ "${LC_ALL:-}" = C.UTF-8 ]; then
    export LC_ALL=en_US.utf8
fi
