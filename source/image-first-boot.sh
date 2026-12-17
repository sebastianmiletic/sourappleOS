#!/bin/sh
# The upstream launcher stays available if first-boot provisioning fails.
bundle=/opt/sourapple
frontend=/opt/muos/script/mux/frontend.sh
upstream=$bundle/muos-frontend.sh
payload=$bundle/payload.tar.gz

if ! grep -qs ' /mnt/mmc ' /proc/mounts; then
    exec "$upstream" "$@"
fi

(
    set -e
    . /opt/muos/script/var/config.sh
    [ "$(GET_VAR device board/name)" = rg35xx-pro ]
    [ "$(cat /opt/muos/config/system/build)" = db2a3bd0 ]
    mkdir -p /mnt/mmc/MUOS/development /mnt/mmc/MUSIC
    work=$(mktemp -d /mnt/mmc/MUOS/development/.sourapple-image.XXXXXX)
    trap 'rm -rf "$work"' EXIT
    tar -xzf "$payload" -C "$work"
    # Install the frontend last so a failed first boot can retry cleanly.
    mv "$work/opt/muos/script/mux/frontend.sh" "$bundle/frontend.next"
    cp -R "$work/opt/." /opt/
    cp -R "$work/mnt/mmc/." /mnt/mmc/
    if [ -d "$work/etc/profile.d" ]; then
        cp -R "$work/etc/profile.d/." /etc/profile.d/
    fi
    python3 /mnt/mmc/MUOS/development/sourapple-configure.py
    SET_VAR config theme/active sourapple
    # Use the firmware's deferred audio start to bring up Home sooner.
    SET_VAR config settings/advanced/audio_ready 0
    /opt/muos/script/system/os_release.sh
    . /opt/muos/script/var/theme.sh
    UPDATE_BOOTLOGO || :
    chmod 755 "$bundle/frontend.next"
    mv "$bundle/frontend.next" "$frontend"
)
if [ "$?" -eq 0 ]; then
    exec "$frontend" "$@"
fi

printf '%s\n' 'sourappleOS provisioning failed. Starting MustardOS recovery frontend.' >&2
exec "$upstream" "$@"
