#!/bin/sh
# HELP: GitHub CLI with account login, repositories, issues and pull requests.
# ICON: terminal
# GRID: GitHub
dir=${1:-$(dirname "$0")}
exec /opt/muos/frontend/muxterm -s 15 -- /bin/bash --noprofile --rcfile "$dir/github.bashrc" -i
