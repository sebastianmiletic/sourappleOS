#!/bin/sh
# HELP: Wave Terminal
# ICON: terminal
# GRID: Wave Terminal
dir=$(dirname "$0")
exec /opt/muos/frontend/muxterm -s 15 -- "$dir/wave-shell.sh"
