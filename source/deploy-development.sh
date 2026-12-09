#!/bin/bash
set -euo pipefail
work_dir="$(cd "$(dirname "$0")" && pwd)"
host=${1:?Pass the verified SSH endpoint}
socket=${2:-"$work_dir/hotspot.sock"}
remote=(ssh -S "$socket" -o BatchMode=yes "$host")
stage=/tmp/mugar-epic-install
"${remote[@]}" "mkdir -p '$stage/home' '$stage/explorer/epic-cody' '$stage/slides' '$stage/wallpapers' '$stage/chrome' '$stage/icons' '$stage/wave-terminal' '$stage/brand'"
COPYFILE_DISABLE=1 tar -C "$work_dir/mugar-build/centered" -cf - explore.png collection.png history.png apps.png search.png balatro.png terminal.png fishy.png chlamydia.png info.png config.png reboot.png shutdown.png |
    "${remote[@]}" "tar -xf - -C '$stage/home'"
COPYFILE_DISABLE=1 tar -C "$work_dir/mugar-build/home-sprites" -cf - . |
    "${remote[@]}" "tar -xf - -C '$stage/slides'"
COPYFILE_DISABLE=1 tar -C "$work_dir/mugar-build/home-wallpapers" -cf - . |
    "${remote[@]}" "tar -xf - -C '$stage/wallpapers'"
COPYFILE_DISABLE=1 tar -C "$work_dir/mugar-build/home-chrome" -cf - . |
    "${remote[@]}" "tar -xf - -C '$stage/chrome'"
COPYFILE_DISABLE=1 tar -C "$work_dir/mugar-build/quick-icons" -cf - . |
    "${remote[@]}" "tar -xf - -C '$stage/icons'"
COPYFILE_DISABLE=1 tar -C "$work_dir/mugar-build/wave-brand" -cf - . |
    "${remote[@]}" "tar -xf - -C '$stage/brand'"
COPYFILE_DISABLE=1 tar -C "$work_dir/wave-terminal" -cf - . |
    "${remote[@]}" "tar -xf - -C '$stage/wave-terminal'"
COPYFILE_DISABLE=1 tar -C "$work_dir/explorer" -cf - browse.py display.py library.py customize.py platforms.json game-notes.json codex-shell.sh codex-osk.conf codex-console.py wave-controls.sh wave-music.py |
    "${remote[@]}" "tar -xf - -C '$stage/explorer'"
(
    cd "$work_dir/explorer/epic-cody"
    find systems -maxdepth 1 -type f -name '*.jpg' ! -name '*-poster.jpg' -print |
        COPYFILE_DISABLE=1 tar -cf - -T - background.png game-frame.png Acre.otf BebasNeue.otf CREDITS.txt
) | "${remote[@]}" "tar -xf - -C '$stage/explorer/epic-cody'"
"${remote[@]}" "cat > '$stage/frontend.sh'" < "$work_dir/explorer/frontend.epic"
"${remote[@]}" "cat > '$stage/libmugar-launch.so'" < "$work_dir/mugar-build/libmugar-slide.so"

"${remote[@]}" 'sh -s' <<'REMOTE'
set -e
theme=/mnt/mmc/MUOS/theme/mugar
wall="$theme/640x480/image/wall/muxlaunch"
stage=/tmp/mugar-epic-install
backup=/mnt/mmc/MUOS/development/wave-backup/before-epic-cody
frontend=/opt/muos/script/mux/frontend.sh
lib=/opt/muos/frontend/custom/libmugar-launch.so
[ -d "$wall" ] && [ -f "$theme/explorer/browse.py" ]
python3 - "$stage" <<'PY'
import sys
from pathlib import Path
root=Path(sys.argv[1])
for name in ('browse.py','display.py','library.py','customize.py','codex-console.py','wave-music.py'):
    path=root/'explorer'/name
    compile(path.read_text(), str(path), 'exec')
for name in ('explore','collection','history','apps','balatro','terminal','search','fishy','chlamydia','info','config','reboot','shutdown'):
    image=(root/'home'/f'{name}.png').read_bytes()
    assert image[:8]==b'\x89PNG\r\n\x1a\n'
    assert int.from_bytes(image[16:20], 'big')==640 and int.from_bytes(image[20:24], 'big')==480
PY
sh -n "$stage/frontend.sh"
LD_PRELOAD="$stage/libmugar-launch.so" LD_TRACE_LOADED_OBJECTS=1 LD_WARN=1 LD_BIND_NOW=1 /opt/muos/frontend/muxfrontend >"$stage/link-check.txt" 2>&1
if grep -E 'not found|undefined symbol' "$stage/link-check.txt"; then exit 1; fi

mkdir -p "$backup/home" "$backup/explorer"
for name in explore collection history apps search balatro terminal fishy chlamydia info config reboot shutdown; do
    if [ -f "$wall/$name.png" ] && [ ! -f "$backup/home/$name.png" ]; then
        cp -p "$wall/$name.png" "$backup/home/$name.png"
    fi
    cp "$stage/home/$name.png" "$wall/$name.png.new"
done
for file in browse.py display.py library.py; do
    [ -f "$backup/explorer/$file" ] || cp -p "$theme/explorer/$file" "$backup/explorer/$file"
    cp "$stage/explorer/$file" "$theme/explorer/$file.new"
done
[ -f "$backup/frontend.sh" ] || cp -p "$frontend" "$backup/frontend.sh"
[ -f "$backup/libmugar-launch.so" ] || cp -p "$lib" "$backup/libmugar-launch.so"
while IFS= read -r name; do
    case "$name" in
        browse.py|display.py|library.py) mv "$theme/explorer/$name.new" "$theme/explorer/$name";;
    esac
done <<'FILES'
browse.py
display.py
library.py
FILES
mkdir -p "$theme/explorer/epic-cody"
cp -R "$stage/explorer/epic-cody/." "$theme/explorer/epic-cody/"
cp "$stage/explorer/platforms.json" "$theme/explorer/platforms.json"
cp "$stage/explorer/customize.py" "$theme/explorer/customize.py"
for file in codex-shell.sh codex-osk.conf codex-console.py wave-controls.sh wave-music.py game-notes.json; do
    cp "$stage/explorer/$file" "$theme/explorer/"
done
chmod 755 "$theme/explorer/codex-shell.sh"
mkdir -p "$theme/home-slide/wallpapers" "$theme/home-slide/chrome" "$theme/quick-icons" "$theme/wave-brand" "/mnt/mmc/MUOS/application/Wave Terminal" /mnt/mmc/MUSIC /mnt/mmc/MUOS/logo
cp "$stage/slides/"*.png "$theme/home-slide/"
cp "$stage/wallpapers/"*.png "$theme/home-slide/wallpapers/"
cp "$stage/chrome/"*.png "$theme/home-slide/chrome/"
cp "$stage/icons/"*.png "$theme/quick-icons/"
cp "$stage/brand/"wave-*.png "$theme/wave-brand/"
cp "$stage/brand/bootlogo.bmp" "$theme/640x480/bootlogo.bmp"
cp "$stage/brand/WaveOS.png" /mnt/mmc/MUOS/logo/WaveOS.png
printf '%s\n' "WaveOS" >"$theme/name.txt"
cp "$stage/wave-terminal/"* "/mnt/mmc/MUOS/application/Wave Terminal/"
chmod 755 "/mnt/mmc/MUOS/application/Wave Terminal/"*.sh
for name in explore collection history apps search balatro terminal fishy chlamydia info config reboot shutdown; do
    mv "$wall/$name.png.new" "$wall/$name.png"
done
cp "$stage/frontend.sh" "$frontend.new"
chmod 755 "$frontend.new"
cp "$stage/libmugar-launch.so" "$lib.new"
mv "$frontend.new" "$frontend"
mv "$lib.new" "$lib"
sync
. /opt/muos/script/var/service.sh
if [ "$(GET_VAR config theme/active)" = mugar ] && pgrep -x muxlaunch >/dev/null; then
    FRONTEND restart launcher
fi
printf '%s\n' 'Mugar carousel, customization, Epic Cody Explorer, and Mustard Terminal shortcuts installed.'
REMOTE
