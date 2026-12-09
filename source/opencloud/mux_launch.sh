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
# Log errors from SDL and the decoder without recording the stream addresses.
exec ./opencloud 2>"$PWD/opencloud.log"
