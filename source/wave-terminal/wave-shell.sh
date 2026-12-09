#!/bin/sh
export PATH="/usr/local/bin:$PATH"
set -eu
export WAVE_WORKSPACE=/mnt/mmc/MUOS/development/projects
export WAVE_SSH_CONFIG=/mnt/mmc/MUOS/development/wave-terminal/ssh.conf
mkdir -p "$WAVE_WORKSPACE" "$(dirname "$WAVE_SSH_CONFIG")"
cd "$WAVE_WORKSPACE"
exec /bin/bash --noprofile --rcfile "$(dirname "$0")/wave.bashrc" -i
