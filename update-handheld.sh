#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
remote=${1:?Pass root at the handheld IP address}
socket=${2:-}
ssh_options=()
if [[ -n $socket ]]; then ssh_options=(-S "$socket"); fi
stage=$(ssh "${ssh_options[@]}" "$remote" 'set -e
    grep -qx BUILD_ID=db2a3bd0 /etc/os-release
    . /opt/muos/script/var/config.sh
    [ "$(GET_VAR device board/name)" = rg35xx-pro ]
    mktemp -d /mnt/mmc/MUOS/development/.sourapple-update.XXXXXX')
[[ $stage =~ ^/mnt/mmc/MUOS/development/\.sourapple-update\.[A-Za-z0-9]+$ ]]
ssh "${ssh_options[@]}" "$remote" "cat > '$stage/payload.tar.gz'" < SourAppleOS-update.tar.gz
ssh "${ssh_options[@]}" "$remote" "sh -s '$stage'" <<'REMOTE'
set -eu
stage=$1
mkdir "$stage/payload" "$stage/backup"
gzip -dc "$stage/payload.tar.gz" | tar -C "$stage/payload" -xf -
cd "$stage/payload"
sh -n ./opt/muos/script/mux/frontend.sh
lib=opt/muos/frontend/custom/libmugar-launch.so
LD_PRELOAD="$PWD/$lib" LD_TRACE_LOADED_OBJECTS=1 LD_WARN=1 LD_BIND_NOW=1 /opt/muos/frontend/muxfrontend >"$stage/link.txt" 2>&1
if grep -Eq 'not found|undefined symbol' "$stage/link.txt"; then
    cat "$stage/link.txt" >&2
    exit 1
fi
python3 - <<'PY'
from pathlib import Path
from shutil import copy2
home=Path.cwd()
backup=home.parent/'backup'
themes=Path('/mnt/mmc/MUOS/theme')
legacy, current=themes/'mugar', themes/'sourapple'
if legacy.is_dir() and not current.exists():
    legacy.rename(current)
for file in sorted(home.rglob('*')):
    if not file.is_file():
        continue
    relative=file.relative_to(home)
    target=Path('/')/relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        original=backup/relative
        original.parent.mkdir(parents=True, exist_ok=True)
        copy2(target, original)
    stage=target.with_name(target.name+'.sour-new')
    copy2(file, stage)
    stage.replace(target)
PY
python3 /mnt/mmc/MUOS/development/sourapple-configure.py
. /opt/muos/script/var/theme.sh
UPDATE_BOOTLOGO
sync
printf 'sourappleOS installed. Automatic backups are under %s/backup.\n' "$stage"
REMOTE
