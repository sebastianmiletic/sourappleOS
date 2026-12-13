#!/bin/sh
# Cache only display values. Credentials are never read.
set -eu
status=/run/sourapple-quick
mkdir -p "$status"
if [ "${1:-}" = signal ]; then
    timeout 1 /usr/sbin/iw dev wlan0 link 2>/dev/null |
        awk '$1 == "signal:" && $2 ~ /^-[0-9]+$/ {print $2; exit}' > "$status/signal.$$"
    mv "$status/signal.$$" "$status/signal"
    exit 0
fi
wifi=$(timeout 1 wpa_cli -i wlan0 status 2>/dev/null | sed -n 's/^ssid=//p' | head -n1)
address=$(timeout 1 bluetoothctl devices Connected 2>/dev/null | awk '$1 == "Device" {print $2; exit}')
device=
if [ -n "$address" ]; then
    device=$(timeout 1 bluetoothctl info "$address" 2>/dev/null | sed -n 's/^[[:space:]]*Alias: //p' | head -n1)
fi
printf '%s\n' "$wifi" > "$status/wifi.$$"
printf '%s\n' "$device" > "$status/bluetooth.$$"
mv "$status/wifi.$$" "$status/wifi"
mv "$status/bluetooth.$$" "$status/bluetooth"
