#!/bin/sh
# HELP: Browse OpenCloud and play compatible movies, episodes and live streams.
# ICON: video
# GRID: OpenCloud

app_dir=${1:-$(dirname "$0")}
cd "$app_dir" || exit 1
if [ -r /opt/muos/script/var/display.sh ]; then
    . /opt/muos/script/var/display.sh
    SETUP_SDL_ENVIRONMENT
    SET_VAR system foreground_process opencloud
fi
export OPENCLOUD_STATE="$PWD/opencloud-state.bin"
export OPENCLOUD_FFMPEG="${OPENCLOUD_FFMPEG:-/usr/bin/ffmpeg}"
if [ -S /run/pipewire-0 ]; then
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run}"
    export PIPEWIRE_RUNTIME_DIR="${PIPEWIRE_RUNTIME_DIR:-/run}"
    export PIPEWIRE_LATENCY="${PIPEWIRE_LATENCY:-4096/48000}"
fi
# Log errors from SDL and the decoder without recording the stream addresses.
exec ./opencloud 2>"$PWD/opencloud.log"
