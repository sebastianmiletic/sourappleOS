#!/bin/sh
# HELP: Browse videos with the controller and open the selected watch page.
# ICON: video
# GRID: YouTube
set -eu

app=${1:-$(dirname "$0")}
browser="/mnt/mmc/MUOS/application/OpenCloud Browser/mux_launch.sh"
explorer=/mnt/mmc/MUOS/theme/sourapple/explorer
request=$(mktemp /tmp/sourapple-youtube.XXXXXX)
governor=/sys/devices/system/cpu/cpufreq/policy0/scaling_governor
previous=
cleanup() {
    rm -f "$request"
    if [ -n "$previous" ] && [ "$(cat "$governor")" = schedutil ]; then
        printf '%s\n' "$previous" > "$governor"
    fi
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP
if [ -x "$browser" ] && [ -x /opt/opencloud-browser/usr/bin/firefox-esr ]; then
    . /opt/muos/script/var/display.sh
    SETUP_SDL_ENVIRONMENT
    python3 "$explorer/browse.py" youtube "$app" "$request"
    [ -s "$request" ] || exit 0
    IFS= read -r video <"$request"
    case "$video" in
        *[!A-Za-z0-9_-]*|'') exit 1 ;;
        ???????????) ;;
        *) exit 1 ;;
    esac
    if [ -w "$governor" ] && [ "$(cat "$governor")" = powersave ]; then
        if printf 'schedutil\n' > "$governor"; then previous=powersave; fi
    fi
    export OPENCLOUD_BROWSER_URL="https://m.youtube.com/watch?v=$video"
    "$browser" "$(dirname "$browser")"
    exit $?
fi
/bin/sh "$app/public-video.sh" "$app"
