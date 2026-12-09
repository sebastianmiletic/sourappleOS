#!/bin/sh
export PATH="/usr/local/bin:$PATH"
set -u
project=/mnt/mmc/MUOS/development/projects
mkdir -p "$project"
cd "$project" || exit 1
python3 "$(dirname "$0")/codex-console.py"
exec /bin/bash --noprofile --norc -i
