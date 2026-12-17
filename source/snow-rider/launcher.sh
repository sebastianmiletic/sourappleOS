#!/bin/sh
# Native SDL2 build of the NumPlay Snow Rider 3D port.
set -eu
app_dir="$(dirname "$0")/SnowRider3D"
mkdir -p "$app_dir/saves"
export NP_SAVES="$app_dir/saves"
. /opt/muos/script/var/display.sh
SETUP_SDL_ENVIRONMENT
cd "$app_dir"
exec ./snow-rider
