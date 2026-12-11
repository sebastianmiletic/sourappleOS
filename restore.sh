#!/usr/bin/env bash
set -euo pipefail

remote=${1:?Usage: ./restore.sh root@HANDHELD_IP}
root="$(cd "$(dirname "$0")" && pwd)"
(
    cd "$root"
    shasum -a 256 -c WaveOS-overlay.sha256
)
stage=$(ssh "$remote" 'set -e
    [ "$(uname -m)" = aarch64 ]
    grep -qx BUILD_ID=db2a3bd0 /etc/os-release
    . /opt/muos/script/var/config.sh
    [ "$(GET_VAR device board/name)" = rg35xx-pro ]
    mkdir -p /mnt/mmc/MUOS/development
    mktemp -d /mnt/mmc/MUOS/development/.waveos-restore.XXXXXX')
[[ "$stage" =~ ^/mnt/mmc/MUOS/development/\.waveos-restore\.[A-Za-z0-9]+$ ]]
ssh "$remote" "cat > '$stage/overlay.tar.gz'" < "$root/WaveOS-overlay.tar.gz"
for app_package in rgterm.muxzip SimpleTerminal.muxapp; do
    if [[ -f "$root/packages/$app_package" ]]; then
        ssh "$remote" "cat > '$stage/$app_package'" < "$root/packages/$app_package"
    fi
done
if [[ -f "$root/packages/OpenCloud-muOS.muxapp" ]]; then
    ssh "$remote" "cat > '$stage/OpenCloud-muOS.muxapp'" < "$root/packages/OpenCloud-muOS.muxapp"
    ssh "$remote" "cat > '$stage/opencloud-launch.sh'" < "$root/source/opencloud/mux_launch.sh"
fi
if [[ -f "$root/packages/openssh-client-muos-arm64.tar.gz" ]]; then
    ssh "$remote" "cat > '$stage/openssh-client.tar.gz'" < "$root/packages/openssh-client-muos-arm64.tar.gz"
fi
if [[ -f "$root/packages/codex-0.174.0-aarch64-linux-musl.tar.gz" ]]; then
    ssh "$remote" "cat > '$stage/codex.tar.gz'" < "$root/packages/codex-0.174.0-aarch64-linux-musl.tar.gz"
    ssh "$remote" "cat > '$stage/install-codex.sh'" < "$root/source/install-codex-on-muos.sh"
fi
ssh "$remote" "sh -s '$stage'" <<'REMOTE'
set -eu
stage=$1
mkdir -p "$stage/overlay" "$stage/backup"
gzip -dc "$stage/overlay.tar.gz" | tar -C "$stage/overlay" -xf -
test -f "$stage/overlay/mnt/mmc/MUOS/theme/mugar/version.txt"
sh -n "$stage/overlay/opt/muos/script/var/boot.sh"
sh -n "$stage/overlay/opt/muos/script/mux/frontend.sh"
LD_PRELOAD="$stage/overlay/opt/muos/frontend/custom/libmugar-launch.so" LD_TRACE_LOADED_OBJECTS=1 LD_WARN=1 LD_BIND_NOW=1     /opt/muos/frontend/muxfrontend >"$stage/link-check.txt" 2>&1
if grep -Eq 'not found|undefined symbol' "$stage/link-check.txt"; then
    cat "$stage/link-check.txt" >&2
    exit 1
fi
for item in opt/muos/script/var/boot.sh opt/muos/script/mux/frontend.sh opt/muos/frontend/custom/libmugar-launch.so     "mnt/mmc/MUOS/theme/mugar" "mnt/mmc/MUOS/application/Wave Terminal" "mnt/mmc/MUOS/application/GitHub" "mnt/mmc/MUOS/application/YouTube" "mnt/mmc/MUOS/application/OpenCloud" "mnt/mmc/MUOS/application/rgterm" "mnt/mmc/MUOS/application/SimpleTerminal"; do
    if [ -e "/$item" ]; then
        mkdir -p "$stage/backup/$(dirname "$item")"
        cp -Rp "/$item" "$stage/backup/$item"
    fi
done
mkdir -p /opt/muos/frontend/custom /mnt/mmc/MUOS/theme /mnt/mmc/MUOS/application /mnt/mmc/MUSIC /mnt/mmc/MUOS/logo
cp -R "$stage/overlay/mnt/mmc/MUOS/theme/mugar" /mnt/mmc/MUOS/theme/
for app in "$stage/overlay/mnt/mmc/MUOS/application/"*; do
    [ ! -d "$app" ] || cp -R "$app" /mnt/mmc/MUOS/application/
done
for catalogue in "$stage/overlay/mnt/mmc/MUOS/info/catalogue/"*; do
    [ -d "$catalogue/preview" ] || continue
    target="/mnt/mmc/MUOS/info/catalogue/${catalogue##*/}/preview"
    mkdir -p "$target"
    for image in "$catalogue/preview/"*.jpg; do
        name=${image##*/}
        if [ ! -e "$target/$name" ] && [ ! -e "$target/${name%.jpg}.png" ] && [ ! -e "$target/${name%.jpg}.webp" ]; then
            cp "$image" "$target/$name"
        fi
    done
done
for app_package in rgterm.muxzip SimpleTerminal.muxapp; do
    if [ -f "$stage/$app_package" ]; then
        THEME_INSTALLING=1 /opt/muos/script/mux/extract.sh "$stage/$app_package" launcher
    fi
done
if [ -f "$stage/OpenCloud-muOS.muxapp" ]; then
    THEME_INSTALLING=1 /opt/muos/script/mux/extract.sh "$stage/OpenCloud-muOS.muxapp" launcher
    sh -n "$stage/opencloud-launch.sh"
    cp "$stage/opencloud-launch.sh" /mnt/mmc/MUOS/application/OpenCloud/mux_launch.sh
    chmod 755 /mnt/mmc/MUOS/application/OpenCloud/mux_launch.sh
    cp -p /mnt/mmc/MUOS/application/OpenCloud/mux_launch.sh /mnt/mmc/MUOS/application/OpenCloud/mux_launch.native.sh
fi
if [ -f "$stage/overlay/mnt/mmc/MUOS/logo/WaveOS.png" ]; then
    cp "$stage/overlay/mnt/mmc/MUOS/logo/WaveOS.png" /mnt/mmc/MUOS/logo/
fi
for file in opt/muos/script/var/boot.sh opt/muos/script/mux/frontend.sh opt/muos/frontend/custom/libmugar-launch.so; do
    cp -p "$stage/overlay/$file" "/$file.wave-new"
    mv "/$file.wave-new" "/$file"
done
if [ -f "$stage/openssh-client.tar.gz" ] && [ ! -x /usr/local/bin/ssh ] && ! command -v ssh >/dev/null 2>&1; then
    gzip -dc "$stage/openssh-client.tar.gz" | tar -C / -xf -
    /usr/local/bin/ssh -V
fi
if [ -f "$stage/codex.tar.gz" ] && ! command -v codex >/dev/null 2>&1; then
    sh "$stage/install-codex.sh" "$stage/codex.tar.gz"
fi
. /opt/muos/script/var/config.sh
SET_VAR config theme/active mugar
. /opt/muos/script/var/theme.sh
if ! UPDATE_BOOTLOGO; then
    printf '%s\n' 'WaveOS boot logo is also available in Boot Logo Selection.'
fi
sync
printf 'WaveOS installed. Backups are in %s/backup. Reboot to load the theme.\n' "$stage"
REMOTE
