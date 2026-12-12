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

RUNTIME = Path("/run/sourapple-quick")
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
    current = re.search(r"^ssid=(.*)$", command("wpa_cli", "-i", "wlan0", "status"), re.M)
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
    return sorted(profiles, key=lambda entry: entry[2] != "Connected")


def options(kind):
    if kind == "wifi":
        return wifi_options() + [("settings", "Wi-Fi settings", "Add a network")]
    paired = bluetooth_devices("Paired")
    connected = bluetooth_devices("Connected")
    entries = [(address, name, "Connected" if address in connected else "Paired")
               for address, name in (paired | connected).items()]
    return sorted(entries, key=lambda entry: entry[2] != "Connected")


def store_rows(kind):
    RUNTIME.mkdir(parents=True, exist_ok=True)
    entries = options(kind)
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


def route_headphones(address):
    token = address.replace(":", "_").lower()
    for attempt in range(5):
        nodes = pipewire_nodes()
        for node in nodes:
            props = node.get("info", {}).get("props", {})
            name = props.get("node.name", "")
            if props.get("media.class") == "Audio/Sink" and name.startswith("bluez_output.") and token in name.lower():
                command("wpctl", "set-default", str(node["id"]))
                time.sleep(.12)
                return f"bluez_output.{token}" in command("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@").lower()
        if attempt == 0:
            for node in nodes:
                info = node.get("info", {})
                if token in info.get("props", {}).get("device.name", "").lower():
                    profiles = info.get("params", {}).get("EnumProfile", [])
                    profile = next((p for p in profiles if p.get("name") == "a2dp-sink"), None)
                    if profile:
                        command("wpctl", "set-profile", str(node["id"]), str(profile["index"]))
        time.sleep(.35)
    return False


def audio_device(address):
    return "0000110b-0000-1000-8000-00805f9b34fb" in command("bluetoothctl", "info", address)


def select_row(kind, key):
    entry = next((row for row in options(kind) if row[0] == key), None)
    if not entry or entry[0] in ("current", "settings"):
        return
    if kind == "wifi":
        if entry[2] != "Connected":
            command(NETWORK, "connect", entry[0].split(":", 1)[1], timeout=45)
    elif entry[2] == "Connected":
        command("bluetoothctl", "--timeout", "8", "disconnect", key, timeout=10)
    else:
        command("bluetoothctl", "--timeout", "10", "connect", key, timeout=12)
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
        routed = set()
        while True:
            connected = set(bluetooth_devices("Connected"))
            routed &= connected
            for address in connected - routed:
                if not audio_device(address) or route_headphones(address):
                    routed.add(address)
            time.sleep(4)


if __name__ == "__main__":
    if sys.argv[1:] == ["watch"]:
        monitor_audio()
    elif len(sys.argv) > 2 and sys.argv[2] in ("wifi", "bluetooth"):
        if sys.argv[1] == "list":
            store_rows(sys.argv[2])
        elif sys.argv[1] == "select" and len(sys.argv) == 4:
            select_row(sys.argv[2], sys.argv[3])
