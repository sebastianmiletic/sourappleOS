#!/usr/bin/env bash
set -euo pipefail
project="$(cd "$(dirname "$0")" && pwd)"
frontend=${1:?Pass the MustardOS frontend checkout at 876f00d5499a2f6a5e76e52c2b711b478980feb2}
zig=${ZIG:-zig}
sdl=${SDL_INCLUDE:-/opt/homebrew/include}
test "$(git -C "$frontend" rev-parse HEAD)" = 876f00d5499a2f6a5e76e52c2b711b478980feb2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 "$project/build-saver.py" "$frontend/common/saver/dvd.c" "$work/dvd.c"
"$zig" cc -target aarch64-linux-gnu.2.36 -mcpu=cortex_a53 -D_GNU_SOURCE \
    -I"$frontend" -I"$frontend/common" -I"$frontend/vendor" -I"$sdl" -I"$sdl/SDL2" \
    -fPIC -O2 -c "$work/dvd.c" -o "$work/dvd.o"
"$zig" cc -target aarch64-linux-gnu.2.36 -mcpu=cortex_a53 -D_GNU_SOURCE -DTEST_IMAGE=0 \
    -DLV_CONF_INCLUDE_SIMPLE -I"$frontend" -I"$frontend/common" -I"$frontend/module" -I"$frontend/vendor" -I"$frontend/vendor/lvgl" \
    -I"$project/include" -I"$sdl" -I"$sdl/SDL2" -fPIC -O2 -c "$project/muxlaunch.c" -o "$work/muxlaunch.o"
python3 "$project/build-network-profile.py" "$frontend/module/muxnetprofile.c" "$work/muxnetprofile.c"
"$zig" cc -target aarch64-linux-gnu.2.36 -mcpu=cortex_a53 -D_GNU_SOURCE -DTEST_IMAGE=0 \
    -DLV_CONF_INCLUDE_SIMPLE -I"$frontend" -I"$frontend/common" -I"$frontend/module" -I"$frontend/vendor" -I"$frontend/vendor/lvgl" \
    -I"$project/include" -I"$sdl" -I"$sdl/SDL2" -fPIC -O2 -c "$work/muxnetprofile.c" -o "$work/muxnetprofile.o"
python3 "$project/build-settings-menu.py" "$frontend/module/muxconfig.c" "$work/muxconfig.c"
"$zig" cc -target aarch64-linux-gnu.2.36 -mcpu=cortex_a53 -D_GNU_SOURCE -DTEST_IMAGE=0 \
    -DLV_CONF_INCLUDE_SIMPLE -I"$frontend" -I"$frontend/common" -I"$frontend/module" -I"$frontend/vendor" -I"$frontend/vendor/lvgl" \
    -I"$project/include" -I"$sdl" -I"$sdl/SDL2" -fPIC -O2 -c "$work/muxconfig.c" -o "$work/muxconfig.o"
"$zig" cc -target aarch64-linux-gnu.2.36 -shared -Wl,-soname,libmugar-launch.so \
    "$work/muxlaunch.o" "$work/dvd.o" "$work/muxnetprofile.o" "$work/muxconfig.o" -o "$project/libmugar-launch.so"

cp -R "$frontend/input" "$work/input"
python3 "$project/build-input.py" "$work/input/common/uinput.c"
make -s -j4 -C "$work/input" BUILDDIR="$work/input-build" \
    CC="$zig cc -target aarch64-linux-gnu.2.36 -mcpu=cortex_a53" \
    CFLAGS="-std=c11 -O2 -D_GNU_SOURCE -ffunction-sections -fdata-sections" LDFLAGS="-Wl,--gc-sections"
cp "$work/input-build/bin/muinput" "$project/sourapple-muinput"
