#!/bin/sh
# HELP: Open YouTube in the handheld's browser runtime.
# ICON: video
# GRID: YouTube
set -eu

app=${1:-$(dirname "$0")}
browser="/mnt/mmc/MUOS/application/OpenCloud Browser/mux_launch.sh"
if [ -x "$browser" ] && [ -x /opt/opencloud-browser/usr/bin/firefox-esr ]; then
    export OPENCLOUD_BROWSER_URL="https://m.youtube.com/"
    exec "$browser" "$(dirname "$browser")"
fi
exec /bin/sh "$app/public-video.sh" "$app"
