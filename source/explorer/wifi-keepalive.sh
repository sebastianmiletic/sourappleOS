#!/bin/sh
# Wireless health is local. An upstream firewall can drop ICMP while Wi-Fi
# and every local service are still working.
iface=$(GET_VAR device network/iface_active)
[ -n "$iface" ] || iface=$(GET_VAR device network/iface)
[ -n "$iface" ] || exit 0
[ -d "/sys/class/net/$iface/wireless" ] || exit 0
power=/sys/module/8821cs/parameters/rtw_power_mgnt
[ ! -w "$power" ] || printf '0\n' >"$power"
iw dev "$iface" set power_save off 2>/dev/null || :

profile=$(GET_VAR config network/active)
[ -n "$profile" ] || exit 0
(
    missed=0
    while [ "$(GET_VAR config network/active)" = "$profile" ]; do
        if [ "$(cat "/sys/class/net/$iface/carrier" 2>/dev/null)" = 1 ] &&
           ip addr show dev "$iface" scope global 2>/dev/null | grep -qE '^[[:space:]]+inet6? '; then
            missed=0
        else
            missed=$((missed + 1))
            if [ "$missed" -ge 6 ] && [ "$(GET_VAR config settings/network/monitor)" = 1 ]; then
                # Let the normal network script and current profile own recovery.
                # A manual Disconnect clears the active profile before this runs.
                setsid -f /bin/sh -c '
                    . /opt/muos/script/var/config.sh
                    [ "$(GET_VAR config network/active)" = "$1" ] || exit 0
                    if [ "$(cat "/sys/class/net/$2/carrier" 2>/dev/null)" = 1 ] &&
                       ip addr show dev "$2" scope global 2>/dev/null | grep -qE "^[[:space:]]+inet6? "; then
                        exit 0
                    fi
                    network=/opt/muos/script/init/async/S02network.sh
                    "$network" disconnect
                    "$network" connect "$1"
                ' keepalive-recover "$profile" "$iface" </dev/null >/dev/null 2>&1
                exit 0
            fi
        fi
        sleep 10
    done
) &
