#!/bin/sh
set -eu

case "$1" in
    /mnt/mmc/ROMS/GC/*.iso|/mnt/mmc/ROMS/WII/*.iso) ;;
    *) exit 1 ;;
esac
[ -f "$1" ] || exit 1
. /opt/muos/script/var/display.sh
SETUP_SDL_ENVIRONMENT
runtime=/mnt/mmc/MUOS/emulator/dolphin
unset LD_PRELOAD
export LD_LIBRARY_PATH="$runtime:/usr/lib:/usr/lib64"
cd "$runtime"
exec /usr/bin/retroarch -c "$runtime/retroarch.cfg" -L "$runtime/dolphin_libretro.so" "$1"
