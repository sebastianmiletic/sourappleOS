"""Use the firmware's Wi-Fi profiles and BlueZ from the Quick panel."""
import configparser
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import airpods

RUNTIME = Path("/run/sourapple-quick")
EFFECTS_VOLUME = Path("/opt/muos/config/settings/general/soundvol")
PROFILES = Path("/run/muos/storage/network")
NETWORK = "/opt/muos/script/init/async/S02network.sh"
DEVICE_LINE = re.compile(r"^Device ([0-9A-F:]{17}) (.+)$", re.M)
ENV = dict(os.environ, XDG_RUNTIME_DIR="/run", PIPEWIRE_RUNTIME_DIR="/run")
for name in ("LD_PRELOAD", "LD_LIBRARY_PATH"):
    ENV.pop(name, None)


def command(*args, timeout=3):
    try:
        result = subprocess.run(args, env=ENV, text=True, capture_output=True, timeout=timeout)
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def bluetooth_devices(category):
    return dict(DEVICE_LINE.findall(command("bluetoothctl", "devices", category)))


def wifi_options():
    status = command("wpa_cli", "-i", "wlan0", "status")
    current = re.search(r"^ssid=(.*)$", status, re.M) if "wpa_state=COMPLETED" in status.splitlines() else None
    ssid = current[1] if current else ""
    profiles = []
    for path in sorted(PROFILES.glob("*.ini")):
        config = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            config.read(path)
            name = config.get("network", "ssid", fallback="")
        except (OSError, ValueError, configparser.Error):
            continue
        if name:
            profiles.append(("profile:" + path.stem, name, "Connected" if name == ssid else "Saved"))
    if ssid and not any(item[1] == ssid for item in profiles):
        profiles.append(("current", ssid, "Connected"))
    profiles.sort(key=lambda entry: entry[2] != "Connected")
    if ssid:
        profiles.insert(1, ("disconnect", "Disconnect Wi-Fi", "Keep Bluetooth on"))
    return profiles


def listening_device(address):
    info = command("bluetoothctl", "info", address)
    match = re.search(r"Modalias: bluetooth:v004cp([0-9a-f]{4})", info, re.I)
    return match[1].lower() if match and match[1].lower() in airpods.SUPPORTED else None


def listening_rows(address, product, current=None):
    if current is None:
        try:
            current = airpods.mode(address)
        except (OSError, ValueError):
            pass
    return [(f"airpods:{address}:{mode}", label, "Active" if mode == current else "AirPods listening mode")
            for mode, label in airpods.MODES.items() if mode != 4 or product in airpods.ADAPTIVE]


def options(kind, listening=True):
    if kind == "wifi":
        return wifi_options() + [("settings", "Wi-Fi settings", "Add a network")]
    paired = bluetooth_devices("Paired")
    connected = bluetooth_devices("Connected")
    entries = [(address, name, "Connected" if address in connected else "Paired")
               for address, name in (paired | connected).items()]
    entries.sort(key=lambda entry: entry[2] != "Connected")
    if listening:
        for address in connected:
            if product := listening_device(address):
                entries.extend(listening_rows(address, product))
                break
    return entries


def store_rows(kind, entries=None):
    RUNTIME.mkdir(parents=True, exist_ok=True)
    entries = options(kind) if entries is None else entries
    target = RUNTIME / (kind + ".tsv")
    temporary = target.with_suffix(f".{os.getpid()}.tmp")
    lines = []
    for key, label, status in entries:
        if "\t" not in key and "\n" not in key:
            lines.append("\t".join((key, " ".join(label.split()), status)))
    temporary.write_text("".join(line + "\n" for line in lines))
    temporary.replace(target)
    return entries


def read_rows(kind):
    try:
        return [line.split("\t") for line in (RUNTIME / (kind + ".tsv")).read_text().splitlines()
                if line.count("\t") == 2]
    except OSError:
        return []


def pipewire_nodes():
    try:
        return json.loads(command("pw-dump") or "[]")
    except ValueError:
        return []


def node_props(node):
    return node.get("info", {}).get("props", {})


def bluetooth_sink(nodes, address):
    prefix = "bluez_output." + address.replace(":", "_").lower()
    sinks = [node for node in nodes if node_props(node).get("media.class") == "Audio/Sink"
             and node_props(node).get("node.name", "").lower().startswith(prefix)]
    return next((node for node in sinks if "a2dp" in node_props(node).get("api.bluez5.profile", "")),
                sinks[0] if sinks else None)


def move_speaker_streams(nodes, sink):
    sinks = {node["id"] for node in nodes if node_props(node).get("media.class") == "Audio/Sink"
             and node_props(node).get("node.name", "").startswith("alsa_output.")}
    streams = {node["id"] for node in nodes if node_props(node).get("media.class") == "Stream/Output/Audio"}
    linked = {link["info"]["output-node-id"] for link in nodes if link.get("type") == "PipeWire:Interface:Link"
              and link.get("info", {}).get("input-node-id") in sinks}
    target = node_props(sink).get("object.serial")
    if target is not None:
        for stream in sorted(streams & linked):
            command("pw-metadata", "-n", "default", str(stream), "target.object", str(target), "Spa:Id")


def keep_audio_route(nodes, sink):
    name = node_props(sink)["node.name"]
    if f'node.name = "{name}"' not in command("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"):
        command("wpctl", "set-default", str(sink["id"]))
    move_speaker_streams(nodes, sink)


def route_headphones(address):
    token = address.replace(":", "_").lower()
    # AirPods 4 ANC can show an active SBC stream while producing no sound.
    prefer_xq = listening_device(address) == "201b"
    for attempt in range(5):
        nodes = pipewire_nodes()
        card = next((node for node in nodes if token in node.get("info", {}).get("props", {})
                     .get("device.name", "").lower()), None)
        profiles = card["info"]["params"] if card else {}
        supported = {profile["name"]: profile["index"] for profile in profiles.get("EnumProfile", [])
                     if profile.get("available") != "no"}
        active = {profile["name"] for profile in profiles.get("Profile", [])}
        if prefer_xq and "a2dp-sink-sbc_xq" in supported:
            prefer_xq = False
            if "a2dp-sink-sbc_xq" not in active:
                command("wpctl", "set-profile", str(card["id"]), str(supported["a2dp-sink-sbc_xq"]))
                time.sleep(.45)
                continue
        if active and not any(name.startswith("a2dp") for name in active) and "a2dp-sink" in supported:
            command("wpctl", "set-profile", str(card["id"]), str(supported["a2dp-sink"]))
            time.sleep(.45)
            continue
        sink = bluetooth_sink(nodes, address)
        if sink is not None:
            keep_audio_route(nodes, sink)
            time.sleep(.12)
            return f"bluez_output.{token}" in command("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@").lower()
        if attempt in (0, 3) and "a2dp-sink" in supported:
            command("wpctl", "set-profile", str(card["id"]), str(supported["a2dp-sink"]))
        time.sleep(.35)
    return False


def audio_device(address):
    return "0000110b-0000-1000-8000-00805f9b34fb" in command("bluetoothctl", "info", address)


def select_row(kind, key):
    if kind == "bluetooth" and key.startswith("airpods:"):
        address, separator, value = key[8:].rpartition(":")
        if not separator or address not in bluetooth_devices("Connected"):
            return
        product = listening_device(address)
        requested = int(value) if value.isdecimal() else 0
        entries = options(kind, listening=False)
        if not product or requested not in airpods.MODES or (requested == 4 and product not in airpods.ADAPTIVE):
            return
        try:
            confirmed = airpods.mode(address, requested)
            entries.extend(listening_rows(address, product, confirmed))
        except OSError:
            message = "Enable Off in AirPods settings" if requested == 1 else "AirPods did not confirm"
            entries.extend((row_key, label, message if row_key == key else status)
                           for row_key, label, status in listening_rows(address, product, 0))
        store_rows(kind, entries)
        return
    entry = next((row for row in options(kind, listening=False) if row[0] == key), None)
    if not entry or entry[0] in ("current", "settings"):
        return
    if kind == "wifi":
        if key == "disconnect":
            command(NETWORK, "disconnect", timeout=15)
        elif entry[2] != "Connected":
            command(NETWORK, "connect", entry[0].split(":", 1)[1], timeout=45)
    elif entry[2] == "Connected":
        command("bluetoothctl", "--timeout", "8", "disconnect", key, timeout=10)
    else:
        command("bluetoothctl", "--timeout", "10", "connect", key, timeout=12)
        if key not in bluetooth_devices("Connected"):
            store_rows(kind, [(address, label, "Couldn't connect" if address == key else status)
                              for address, label, status in options(kind, listening=False)])
            return
        if audio_device(key):
            route_headphones(key)
    store_rows(kind)


def monitor_audio():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with (RUNTIME / "audio.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        known_audio = {}
        active = None
        retry_at = 0
        refresh_at = 0
        while True:
            connected = set(bluetooth_devices("Connected"))
            now = time.monotonic()
            for address in known_audio.keys() - connected:
                del known_audio[address]
            if now >= refresh_at:
                known_audio = {address: True for address, is_audio in known_audio.items() if is_audio}
                refresh_at = now + 15
            for address in connected - known_audio.keys():
                known_audio[address] = audio_device(address)
            headphones = {address for address, is_audio in known_audio.items() if is_audio}
            if headphones:
                nodes = pipewire_nodes()
                preference = command("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@").lower()
                current = next((addr for addr in sorted(headphones)
                                if "bluez_output." + addr.replace(":", "_").lower() in preference), None)
                selected = current or (active if active in headphones else min(headphones))
                sink = bluetooth_sink(nodes, selected)
                if selected != active:
                    active = selected
                    retry_at = 0
                    route_headphones(selected)
                elif sink is not None:
                    keep_audio_route(nodes, sink)
                elif now >= retry_at:
                    route_headphones(selected)
                    retry_at = time.monotonic() + 8
            else:
                active = None
            time.sleep(2 if headphones else 4)


def volume_picker(action, key=None, group=None):
    import music_store
    from game_audio import game_streams

    try:
        effects = min(100, max(0, int(EFFECTS_VOLUME.read_text())))
    except (OSError, ValueError):
        effects = 100
    streams = game_streams(pipewire_nodes(), group) if group else {}
    game = None
    if streams:
        result = command("wpctl", "get-volume", str(next(iter(streams)))).split()
        if len(result) > 1:
            try:
                game = min(100, round(float(result[1]) * 100))
            except ValueError:
                pass
    values = {"music": music_store.music_volume(), "game": game, "effects": effects}
    if action in ("left", "right") and values.get(key) is not None:
        value = min(100, max(0, values[key] + (-5 if action == "left" else 5)))
        if key == "game":
            for node in streams:
                command("wpctl", "set-volume", str(node), f"{value}%")
        else:
            path = music_store.MUSIC_VOLUME if key == "music" else EFFECTS_VOLUME
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            temporary.write_text(f"{value}\n")
            temporary.replace(path)
            if key == "music":
                player = music_store.current()
                if player:
                    try:
                        music_store.mpv_command(player, "set_property", "volume", value)
                    except OSError:
                        pass  # Playback may have ended before the mixer change.
        values[key] = value
    store_rows("volume", [
        (channel, label, f"{values[channel]}%" if values[channel] is not None else "No game audio")
        for channel, label in (("music", "SourApple Music"), ("game", "Game audio"), ("effects", "Menu effects"))
    ])


if __name__ == "__main__":
    if sys.argv[1:] == ["watch"]:
        monitor_audio()
    elif len(sys.argv) > 2 and sys.argv[2] in ("wifi", "bluetooth"):
        if sys.argv[1] == "list":
            store_rows(sys.argv[2])
        elif sys.argv[1] == "select" and len(sys.argv) == 4:
            select_row(sys.argv[2], sys.argv[3])
    elif len(sys.argv) > 2 and sys.argv[2] == "volume":
        group = sys.argv[4] if len(sys.argv) > 4 else ""
        volume_picker(sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else None,
                      int(group) if group.isdecimal() else None)
