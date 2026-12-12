#!/bin/sh
set -eu
. /opt/muos/script/var/audio.sh

case "$1" in
  volume-up|volume-down|mute)
    export XDG_RUNTIME_DIR=/run PIPEWIRE_RUNTIME_DIR=/run
    case "$1" in
      volume-up) set -- SOUR_U ;;
      volume-down) set -- SOUR_D ;;
      mute) set -- SOUR_MUTE ;;
    esac
    exec /opt/muos/script/device/audio.sh "$1"
    ;;
  brightness-up|brightness-down)
    current=$(GET_VAR config settings/general/brightness)
    maximum=$(GET_VAR device screen/bright)
    [ "$maximum" -gt 0 ] || exit 1
    increment=$(( (maximum + 19) / 20 ))
    case "$1" in
      brightness-up) value=$((current + increment));;
      brightness-down) value=$((current - increment));;
    esac
    [ "$value" -lt 1 ] && value=1
    [ "$value" -gt "$maximum" ] && value=$maximum
    exec /opt/muos/script/device/bright.sh "$value"
    ;;
  power)
    policy=/sys/devices/system/cpu/cpufreq/policy0
    state=/run/waveos-power-cap
    if [ -f "$state" ]; then
        cat "$state" >"$policy/scaling_max_freq"
        unlink "$state"
    else
        cap=1008000
        original=$(cat "$policy/scaling_max_freq")
        [ "$original" -gt "$cap" ] || exit 0
        printf '%s\n' "$original" >"$state.new"
        printf '%s\n' "$cap" >"$policy/scaling_max_freq"
        mv "$state.new" "$state"
    fi
    ;;
  music|previous|next)
    unset LD_PRELOAD LD_LIBRARY_PATH
    exec python3 "$(dirname "$0")/wave-music.py" "$1";;
esac
