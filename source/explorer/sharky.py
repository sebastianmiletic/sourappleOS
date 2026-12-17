"""Icarus handheld interface for ESP32 discovery and read-only radio diagnostics."""

import json
import math
from pathlib import Path
from statistics import median
from textwrap import wrap
import time

from controller_text import KEYS, ControllerText
from home_pins import atomic
from icarus_usb import BACKUP_STATUS_COMMAND, CHANNEL_CHOICES, COMMANDS, JOIN_SAVED_WIFI, SSID_INVENTORY, Diagnostics

BG = (10, 10, 12)
BORDER = (45, 45, 48)
TEXT = (235, 235, 238)
DIM = (158, 158, 164)
GREEN = (124, 189, 147)
RED = (222, 116, 121)
WING = (
    "#        ",
    "###      ",
    " ####    ",
    "  # ###  ",
    "   # ### ",
    "     ####",
    "       ##",
    "        #",
)
MENU = (
    ("WiFi", "wifi"),
    ("Bluetooth", "bluetooth"),
    ("GPS", "gps"),
    ("Device", "device"),
    ("Console", "console"),
    ("Help", "help"),
    ("Reboot", "reboot"),
)
TILE_ART = Path(__file__).resolve().parent.parent / "home-slide"
REDUCED_MOTION = Path("/opt/muos/config/settings/visual/reduce_motion")
SLIDE_SECONDS = .25
WIFI, BLUETOOTH, GPS, DEVICE, CONSOLE, HELP, REBOOT = range(len(MENU))
COMMAND_NAMES = tuple(COMMANDS)
RADIOS = {WIFI: "wifi", BLUETOOTH: "ble"}
VISIBLE_ROWS = 8
SORT_LABELS = ("Discovery order", "Strongest signal", "Name A–Z")
EXPORTS = Path("/mnt/mmc/MUOS/diagnostics")

SECTIONS = {
    WIFI: ("Sniffers", "Scanners", "Wardriving", "Attacks", "General"),
    BLUETOOTH: ("BLE Sniffers", "Bluetooth Attacks"),
    DEVICE: ("Device Management", "Storage and Files", "Device Information"),
}

# Inventory entries only. Execution is controlled separately in icarus_usb.
UNAVAILABLE = {
    "General": ("Firmware changes unavailable", ("select", "add", "clearlist", "save", "load", "upload")),
    "BLE Sniffers": ("Tracking unavailable", ("sniffskim", "findmy", "foxhunt")),
    "Device Management": ("Not available on this setup", ("brightness", "update", "led")),
    "Storage and Files": ("Requires SD support and a mounted card", ("backupspiffs", "restorespiffs")),
    "GPS": ("GPS-enabled firmware and receiver required", ("gpsdata", "gps", "nmea", "gpspoi", "gpstracker", "geofence")),
    "Console only": ("Unavailable in Icarus", ("csimotion",)),
}

ATTACK_ENTRIES = {
    "Attacks": (
        "Beacon Spam List", "Beacon Spam Random", "Funny SSID Beacon", "Rick Roll Beacon",
        "Probe Req Flood", "Evil Portal", "Deauth Flood", "AP Clone Spam", "Deauth Targeted",
        "Karma", "Bad Msg", "Bad Msg Targeted", "Assoc Sleep", "Assoc Targeted",
    ),
    "Bluetooth Attacks": (
        "SourApple", "SwiftPair Spam", "Samsung BLE Spam", "Google BLE Spam",
        "Flipper BLE Spam", "BLE Spam All", "Spoof AirTag",
    ),
}
WIFI_SCANNERS = ("Ping Scan", "ARP Scan", "Port Scan All", "SSH Scan",
                 "DNS Scan", "HTTP Scan", "HTTPS Scan", "RDP Scan")
BLUETOOTH_TOOLS = ("Flipper Sniff", "AirTag Sniff", "AirTag Monitor", "BT Wardrive",
                   "BT Wardrive Continue", "Detect Card Skimmers", "Bluetooth Analyzer")


def reference_rows(section, names):
    return [(name, "", ("detail", name, (("Category", section),))) for name in names]


def unavailable_action(label, reason):
    return label, reason, ("detail", label, (("Availability", reason),))


def unavailable_rows(section):
    reason, names = UNAVAILABLE.get(section, ("", ()))
    details = (("Section", section), ("Availability", reason))
    return [(name, reason, ("detail", name, details)) for name in names]



def channel_summary(observations):
    readings = {}
    for row in observations:
        if row.channel is not None:
            readings.setdefault(row.channel, []).append(row.rssi)
    return tuple((channel, len(signals), max(signals), median(signals))
                 for channel, signals in sorted(readings.items()))


def slide_progress(now, started):
    phase = min(1, max(0, (now - started) / SLIDE_SECONDS))
    return phase * phase * (3 - 2 * phase)


class Sharky:
    frame_interval = 1 / 60

    def __init__(self, screen):
        self.screen = screen
        self.diagnostics = Diagnostics()
        self.last_state = None
        self.selection = 0
        self.slide_target = self.slide_from = 0
        self.slide_started = None
        try:
            self.reduce_motion = REDUCED_MOTION.read_text().strip() == "1"
        except OSError:
            self.reduce_motion = False
        self.page = None
        self.scroll = 0
        self.panels = []
        self.keyboard = None
        self.text_target = "command"
        self.history = []
        self.history_cursor = 0
        self.result_filter = {"wifi": "", "ble": ""}
        self.channel_choice = 0
        self.sort_mode = 0
        self.notice = ""
        self.command_index = 0
        self.command_picker = False
        self.help_from_console = False
        self.help_cursor = 0
        self.cursor = 0
        self.detail = None
        self.reboot_confirm = False
        self.return_page = None
        self.live_results = False
        self.probe_launch_error = ""

    def animating(self):
        return self.diagnostics.state is not self.last_state or (
            self.page is None and self.slide_started is not None)

    def slide_position(self, now):
        if self.slide_started is None:
            return self.slide_target
        phase = slide_progress(now, self.slide_started)
        if phase == 1:
            self.slide_started = None
            self.slide_target = self.selection
            return self.slide_target
        return self.slide_from + (self.slide_target - self.slide_from) * phase

    def move_focus(self, step):
        now = time.monotonic()
        self.slide_from = self.slide_position(now)
        self.slide_target += step
        self.selection = self.slide_target % len(MENU)
        self.slide_started = None if self.reduce_motion else now
        if self.reduce_motion:
            self.slide_target = self.selection

    def close(self):
        self.diagnostics.close()

    def handle(self, key):
        state = self.diagnostics.state
        if key == "home" or (key == "back" and self.page is None):
            return False
        if self.keyboard is not None:
            if key == "back":
                self.keyboard = None
            elif key == "start":
                value = self.keyboard.value.strip()
                self.keyboard = None
                if self.text_target != "command":
                    self.result_filter[self.text_target] = value
                    self.cursor = 0
                elif value:
                    if self.page == CONSOLE:
                        self.send_command(value)
                    else:
                        self.activate(("command", value))
                    self.scroll = 0
            elif key in ("prev_tab", "next_tab") and self.text_target == "command":
                step = -1 if key == "prev_tab" else 1
                self.history_cursor = max(0, min(len(self.history), self.history_cursor + step))
                self.keyboard.value = self.history[self.history_cursor] if self.history_cursor < len(self.history) else ""
            else:
                self.keyboard.handle(key)
            return True
        if self.detail is not None:
            if key in ("back", "select"):
                self.detail = None
            elif key in ("up", "down"):
                _, details = self.detail
                self.scroll = min(max(0, len(details) - VISIBLE_ROWS),
                                  max(0, self.scroll + (1 if key == "down" else -1)))
            return True
        if self.page in (CONSOLE, HELP) and self.handle_console(key):
            return True
        if key == "back" and self.page == CONSOLE and self.return_page is not None:
            self.page, self.return_page = self.return_page, None
            self.scroll = 0
            return True
        if key == "back" and self.panels:
            if self.live_results and self.panels[-1][0] in ("Wi-Fi results", "Probe activity", "Packet Count"):
                if not self.probe_launch_error:
                    self.diagnostics.stop_scan()
                self.live_results = False
                self.probe_launch_error = ""
            _, self.cursor = self.panels.pop()
            self.notice = ""
            return True
        if key in ("start", "back"):
            if (state.active_scan or self.live_results) and not self.probe_launch_error:
                self.diagnostics.stop_scan()
            self.live_results = False
            self.probe_launch_error = ""
            self.page = None
            self.panels.clear()
            self.scroll = 0
            self.notice = ""
            self.reboot_confirm = False
            self.return_page = None
        elif self.page is None:
            if key in ("up", "left", "down", "right", "prev_tab", "next_tab"):
                step = 1 if key in ("down", "right", "next_tab") else -1
                self.move_focus(step)
            elif key == "select":
                self.page = self.selection
                self.slide_started = None
                self.slide_target = self.selection
                self.scroll = 0
                self.cursor = 0
                self.panels.clear()
                self.notice = ""
        elif key == "native" and self.page == DEVICE:
            self.diagnostics.refresh(step=1)
        elif self.page not in (CONSOLE, HELP):
            rows = self.menu_rows(state)
            self.cursor = min(self.cursor, len(rows) - 1)
            if key in ("up", "down"):
                next_cursor = max(0, min(len(rows) - 1, self.cursor + (1 if key == "down" else -1)))
                self.cursor = next_cursor
            elif key in ("left", "right") and rows[self.cursor][2][0] == "set_channel":
                self.channel_choice = (self.channel_choice + (-1 if key == "left" else 1)) % len(CHANNEL_CHOICES)
            elif key == "select":
                self.activate(rows[self.cursor][2])
        return True

    def observation_rows(self, mode, observations):
        query = self.result_filter[mode].casefold()
        observations = [item for item in observations if query in item.name.casefold() or
                        (mode == "wifi" and query in item.address.casefold())]
        if self.sort_mode == 1:
            observations = sorted(observations, key=lambda item: (-item.rssi, item.name.casefold()))
        elif self.sort_mode == 2:
            observations = sorted(observations, key=lambda item: item.name.casefold())
        return [(item.name, f"Ch {item.channel} · {item.rssi} dBm" if mode == "wifi" else f"{item.rssi} dBm",
                 ("observation", mode, item)) for item in observations]

    def menu_rows(self, state):
        if self.panels:
            return self.panel_rows(self.panels[-1][0], state)
        if self.page in SECTIONS:
            return [({"BLE Sniffers": "Sniffers", "Bluetooth Attacks": "Attacks"}.get(title, title), "", ("panel", title))
                    for title in SECTIONS[self.page]]
        if self.page == GPS:
            return unavailable_rows("GPS")
        if self.reboot_confirm:
            return [("Cancel", "Return to Reboot", ("cancel_reboot",)), ("Confirm reboot", "Restart the ESP32", ("reboot",))]
        return [("Restart ESP32", "Requires confirmation", ("confirm_reboot",))]

    def panel_rows(self, section, state):
        mode = RADIOS.get(self.page, "wifi")
        if section == "Join saved Wi-Fi":
            return [("Cancel", "Return to WiFi", ("panel_back",)),
                    ("Connect", "ESP32 may switch networks", ("join_saved_wifi",))]
        if section in ATTACK_ENTRIES:
            return reference_rows(section, ATTACK_ENTRIES[section])
        if section == "SSID inventory":
            return [("Refresh", state.ssid_status or "Read the ESP32 inventory", ("read_ssids",)),
                    *((line, "Firmware reply", ("detail", "SSID inventory", (("Reply", line),)))
                      for line in state.ssid_reply if line.strip())]
        if section in ("Wi-Fi results", "BLE results"):
            mode = "wifi" if section == "Wi-Fi results" else "ble"
            result = state.result(mode)
            if self.live_results and section == "Wi-Fi results":
                return self.observation_rows(mode, result.observations) or [("Waiting for access points", result.status or "Listening…", ("notice", "Listening for access points"))]
            rows = [("Result status", result.status or "Waiting for discovery", ("notice", result.status)),
                    ("Sort observations", SORT_LABELS[self.sort_mode], ("sort",)),
                    ("Filter observations", self.result_filter[mode] or "All names", ("filter", mode)),
                    ("Export filtered results", "JSON · no device addresses", ("export", mode)),
                    ("Stop scan", "stopscan", ("stop_scan",))]
            if mode == "wifi":
                rows.append(("Channel analysis", "Observed access points", ("panel", "Channel analysis")))
            matches = self.observation_rows(mode, result.observations)
            rows.extend(matches)
            if not matches:
                message = ("No results match the filter" if result.observations else result.status or
                           ("Scanning…" if state.active_scan else "Start a scan to see observations"))
                rows.append(("No observations yet", message, ("notice", message)))
            return rows
        if section == "Combined results":
            return [("Wi-Fi results", state.wifi.status, ("panel", "Wi-Fi results")),
                    ("BLE results", state.ble.status, ("panel", "BLE results")),
                    ("Stop scan", "stopscan", ("stop_scan",))]
        if section in ("Probe activity", "Packet Count"):
            if self.probe_launch_error:
                return [("Could not start observation", self.probe_launch_error, ("none",))]
            return [(f"Channel {channel:02d}", f"{count} probe reports", ("detail", f"Channel {channel}",
                     (("Reports", str(count)), ("Channel", str(channel)), ("Event", "Wi-Fi probe request"),
                      ("Source", "ESP32 aggregate")))) for channel, count in state.probe_counts] or [
                         ("No reports yet", state.probe_status or "Waiting for ESP32…", ("none",))]
        if section == "Channel analysis":
            return [(f"Channel {channel}", f"{count} observed APs", ("detail", f"Channel {channel}", (
                     ("Access points", str(count)), ("Strongest", f"{peak} dBm"), ("Median", f"{average:g} dBm"))))
                    for channel, count, peak, average in channel_summary(state.wifi.observations)] or [
                        ("No channels observed", "Start Wi-Fi discovery first", ("notice", "Start Wi-Fi discovery first"))]

        def run(label, command):
            return label, command, ("command", command)

        listen = ("Start BLE discovery", "sniffbt", ("scan", "ble"))
        channel = CHANNEL_CHOICES[self.channel_choice]
        actions = {
            "Sniffers": (
                ("Probe Request Sniff", "Nearby Wi-Fi activity", ("probe",)),
                ("Beacon Sniff", "Nearby Wi-Fi and hotspots", ("scan", "wifi", "live")),
                unavailable_action("Deauth Sniff", "Unavailable"),
                ("Packet Count", "Probe requests by channel", ("probe", "Packet Count")),
                unavailable_action("Raw Capture", "Unavailable"),
                unavailable_action("Detect Pine + Pwnagotchi", "Unavailable"),
                unavailable_action("Detect Multissid", "Unavailable"),
                ("Scan AP", "Discover access points", ("scan", "wifi")),
                unavailable_action("Station Sniff", "Unavailable"),
            ),
            "Scanners": tuple(unavailable_action(title, "Unavailable") for title in WIFI_SCANNERS),
            "Wardriving": (
                unavailable_action("Wardrive", "Location logging unavailable"),
                unavailable_action("Station Wardrive", "Station tracking unavailable"),
            ),
            "General": (run("Current receiver channel", "channel"),
                        ("Set receiver channel", f"Left / Right · {channel}", ("set_channel", channel)),
                        ("Access point inventory", "list -a", ("inventory", "wifi")),
                        ("Saved SSIDs", SSID_INVENTORY, ("read_ssids",)),
                        ("Join saved Wi-Fi", "Use an ESP32 profile", ("panel", "Join saved Wi-Fi")),
                        ("Wi-Fi results", state.wifi.status, ("panel", "Wi-Fi results")),
                        ("Combined discovery", state.recon_status, ("recon",)),
                        run("Firmware Recon status", "recon status"),
                        run("Firmware information", "info")),
            "BLE Sniffers": (("Bluetooth Sniffers", listen[1], listen[2]),
                             *reference_rows("Bluetooth", BLUETOOTH_TOOLS), ("BLE results", state.ble.status, ("panel", "BLE results")),
                             ("Observe iBeacons", "sniffbt -t ibeacon", ("scan", "ibeacon")),
                             ("BLE inventory", "list -b", ("inventory", "ble"))),
            "Device Management": (run("Firmware settings", "settings"),
                                  ("Restart ESP32", "Opens confirmation", ("reboot_page",))),
            "Storage and Files": (run("SD root directory", "ls /"), run("Backup status", "backupstatus"),
                                  run("Backup status · machine", BACKUP_STATUS_COMMAND),
                                  ("Read SD diagnostic text", "sdstream · /diagnostics/", ("sd_text",))),
            "Device Information": (run("Firmware information", "info"),
                                  run("Serial protocol", "protocolinfo --machine <transaction-id>"),
                                  ("Refresh USB device", "Identify firmware and hardware", ("refresh",)),
                                  ("Serial baud", f"{self.diagnostics.baud} baud", ("baud",)),
                                  ("USB status", state.status, ("detail", "USB status", (("Connection", state.status),))),
                                  *((label, value, ("detail", label, ((label, value),))) for label, value in state.fields)),
        }
        return [*actions.get(section, ()), *unavailable_rows(section)]

    def open_panel(self, title):
        self.panels.append((title, self.cursor))
        self.cursor = 0

    def help_rows(self):
        return [("Firmware help", "Query available diagnostics", ("command", "help")),
                *((name, summary, ("command", name)) for name, summary in COMMANDS.items() if name != "help"),
                ("sdstream <file>", "Read text under /diagnostics/", ("sd_text",)),
                ("packetcount", "Native packet-rate view not exposed", ("detail", "packetcount", (
                    ("Section", "Wi-Fi / Sniffers"), ("Icarus", "Channel analysis counts observed access points")))),
                *(row for section, names in ATTACK_ENTRIES.items() for row in reference_rows(section, names)),
                *(row for section in UNAVAILABLE for row in unavailable_rows(section))]

    def send_command(self, command, **options):
        self.notice = self.diagnostics.execute(command, **options)
        if not self.notice and (not self.history or self.history[-1] != command):
            self.history = [*self.history[-31:], command]
        self.history_cursor = len(self.history)

    def enter_command(self, value=""):
        self.text_target = "command"
        self.history_cursor = len(self.history)
        self.keyboard = ControllerText(value, keys=(*KEYS[:3], "456789-/. "))
        self.notice = ""

    def export_results(self, mode, result):
        observations = [action[2] for _, _, action in self.observation_rows(mode, result.observations)]
        if not observations:
            self.notice = "No observations to export"
            return
        if self.diagnostics.state.active_scan:
            self.notice = "Wait for discovery to finish"
            return
        name = f"icarus-{mode}-{time.time_ns()}.json"
        snapshot = {"type": mode, "state": result.status, "observations": [
            {"name": item.name, "rssi_dbm": item.rssi, "channel": item.channel} for item in observations]}
        try:
            atomic(EXPORTS / name, json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
        except OSError as error:
            self.notice = f"Could not save results: {error.strerror or error}"
        else:
            self.notice = "Saved in MUOS/diagnostics"

    def activate(self, action):
        kind, *args = action
        self.notice = ""
        state = self.diagnostics.state
        if kind == "panel":
            self.open_panel(args[0])
        elif kind == "panel_back":
            _, self.cursor = self.panels.pop()
        elif kind == "notice":
            self.notice = args[0]
        elif kind == "scan":
            self.send_command({"wifi": "sniffbeacon", "ble": "sniffbt", "ibeacon": "sniffbt -t ibeacon"}[args[0]],
                              **({"continuous": True} if len(args) > 1 else {}))
            if not self.notice:
                self.live_results = len(args) > 1
                self.open_panel("Wi-Fi results" if args[0] == "wifi" else "BLE results")
        elif kind == "inventory":
            self.send_command("list -a" if args[0] == "wifi" else "list -b")
            if not self.notice:
                self.open_panel("Wi-Fi results" if args[0] == "wifi" else "BLE results")
        elif kind == "read_ssids":
            self.send_command(SSID_INVENTORY)
            if not self.notice and (not self.panels or self.panels[-1][0] != "SSID inventory"):
                self.open_panel("SSID inventory")
        elif kind == "probe":
            self.open_panel(args[0] if args else "Probe activity")
            self.live_results = True
            self.send_command("sniffprobe", continuous=True)
            self.probe_launch_error, self.notice = self.notice, ""
        elif kind == "stop_scan":
            self.notice = self.diagnostics.execute("stopscan")
        elif kind == "sort":
            self.sort_mode = (self.sort_mode + 1) % len(SORT_LABELS)
        elif kind == "filter":
            self.text_target = args[0]
            self.keyboard = ControllerText(self.result_filter[self.text_target])
        elif kind == "sd_text":
            self.enter_command("sdstream /diagnostics/")
        elif kind == "export":
            self.export_results(args[0], state.result(args[0]))
        elif kind == "refresh":
            self.diagnostics.refresh()
        elif kind == "baud":
            self.diagnostics.refresh(step=1)
        elif kind in ("command", "set_channel", "join_saved_wifi"):
            if kind == "join_saved_wifi":
                self.send_command(JOIN_SAVED_WIFI, saved_wifi_confirmed=True)
                if not self.notice:
                    _, self.cursor = self.panels.pop()
            else:
                command = f"channel -s {args[0]}" if kind == "set_channel" else args[0]
                self.send_command(command)
            if not self.notice:
                if not self.help_from_console:
                    self.return_page = self.page
                self.help_from_console = False
                self.page = CONSOLE
                self.scroll = 0
        elif kind == "recon":
            self.notice = self.diagnostics.start_recon()
            if not self.notice:
                self.open_panel("Combined results")
        elif kind == "reboot_page":
            self.panels.clear()
            self.page, self.cursor = REBOOT, 0
        elif kind == "observation":
            mode, item = args
            if mode == "wifi" and item.index is not None and not self.live_results:
                self.activate(("command", f"info -a {item.index}"))
                return
            self.detail = (item.name, (("Type", "Wi-Fi access point" if mode == "wifi" else "BLE observation"),
                           ("Address", item.address or "Unavailable"), ("Signal", f"{item.rssi} dBm"),
                           ("Channel", str(item.channel) if item.channel is not None else "Unavailable"),
                           ("Source", "Firmware inventory" if item.index is not None else "Discovery"),
                           ("Firmware index", str(item.index) if item.index is not None else "Unavailable")))
            self.scroll = 0
        elif kind == "detail":
            self.detail = tuple(args)
            self.scroll = 0
        elif kind in ("confirm_reboot", "cancel_reboot"):
            self.reboot_confirm = kind == "confirm_reboot"
            self.cursor = 0
        elif kind == "reboot":
            self.notice = self.diagnostics.reboot()
            self.reboot_confirm = False
            self.cursor = 0

    def handle_console(self, key):
        if self.page == HELP:
            if key == "back" and self.help_from_console:
                self.page, self.help_from_console = CONSOLE, False
                return True
            entries = self.help_rows()
            if key in ("up", "down"):
                self.help_cursor = min(len(entries) - 1, max(0, self.help_cursor + (-1 if key == "up" else 1)))
                return True
            if key == "select":
                self.activate(entries[self.help_cursor][2])
                return True
            return False
        elif key == "erase":
            self.page, self.help_from_console, self.command_picker = HELP, True, False
            return True
        if self.command_picker:
            if key in ("up", "down"):
                next_index = (self.command_index + (-1 if key == "up" else 1)) % len(COMMAND_NAMES)
                self.command_index = next_index
                return True
            if key == "back":
                self.command_picker = False
                return True
            if key == "select":
                self.send_command(COMMAND_NAMES[self.command_index])
                self.command_picker = False
                self.scroll = 0
                return True
            return False
        if key == "edit":
            self.enter_command()
        elif key == "native":
            self.notice = self.diagnostics.execute("stopscan")
        elif key == "select":
            self.command_picker = True
            self.notice = ""
        elif key in ("up", "down"):
            count = len(self.console_view_lines(self.diagnostics.state))
            self.scroll = max(0, min(max(0, count - 9), self.scroll + (1 if key == "up" else -1)))
        else:
            return False
        return True

    @staticmethod
    def console_lines(state):
        return state.console or (*state.lines, *state.activity)

    @classmethod
    def console_view_lines(cls, state):
        return tuple(part for line in cls.console_lines(state)
                     for part in wrap(line, 62, drop_whitespace=False, replace_whitespace=False))

    def draw_list(self, rows, selected, *, top=73, visible=VISIBLE_ROWS):
        d = self.screen
        start = min(max(0, selected - visible // 2), max(0, len(rows) - visible))
        for index, (title, subtitle, *_) in enumerate(rows[start:start + visible], start):
            y = top + (index - start) * 48
            focused = index == selected
            if focused:
                d.rounded(21, y, 598, 43, 10, (43, 44, 54))
            color = (210, 139, 136) if self.panels and self.panels[-1][0] in ATTACK_ENTRIES else (116, 187, 215)
            if self.live_results:
                d.text(">", 30, y + 10, 18, GREEN)
            else:
                d.rounded(30, y + 12, 10, 10, 3, color)
            d.text(title, 52, y + 10, 18, TEXT if focused else DIM, max_width=309)
            d.text(subtitle, 602, y + 12, 14, DIM, max_width=227, align="right")

    def draw_dots(self, count, selected):
        first = 320 - (count - 1) * 15 / 2
        for index in range(count):
            self.screen.rounded(round(first + 15 * index) - 3, 455, 6, 6, 3,
                                TEXT if index == selected else (100, 101, 117))

    def draw_tile(self, x, y, label, note, glyph):
        d = self.screen
        d.box(x, y, 640, 423, (23, 24, 31))
        d.image(TILE_ART / f"icarus-{glyph}-glyph.png", x + 254, y + 64, 132, 132)
        d.text(label, x + 320, y + 216, 36, TEXT, align="center", max_width=592)
        if note:
            d.text(note, x + 320, y + 274, 17, DIM, align="center", max_width=560)

    def draw_carousel(self):
        position = self.slide_position(time.monotonic())
        first = math.floor(position)
        for slot in range(first, math.ceil(position) + 1):
            label, glyph = MENU[slot % len(MENU)]
            self.draw_tile(round(640 * (slot - position)), 57, label, "", glyph)
        for x, direction in ((40, -1), (600, 1)):
            for offset in range(3):
                d = self.screen
                d.draw_line(x + direction * 11, 297 + offset, x - direction * 11, 275 + offset, TEXT)
                d.draw_line(x + direction * 11, 297 + offset, x - direction * 11, 319 + offset, TEXT)
        self.draw_dots(len(MENU), self.selection)

    def draw_header(self, title, connected):
        d = self.screen
        d.box(0, 0, 640, 57, BG)
        d.rounded(12, 7, 616, 43, 13, (24, 25, 31))
        wing_width = len(WING[0])
        for row, feather in enumerate(WING):
            for col, pixel in enumerate(feather):
                if pixel == "#":
                    d.box(24 + col * 2, 21 + row * 2, 2, 2, TEXT)
                    d.box(24 + (wing_width * 2 - col) * 2, 21 + row * 2, 2, 2, TEXT)
        d.text(title, 75, 14, 23, TEXT, max_width=351)
        status = "ESP-32 connected" if connected else "ESP-32 disconnected"
        d.text(status, 598, 19, 15, TEXT if connected else DIM, align="right")
        d.rounded(608, 24, 9, 9, 4, GREEN if connected else RED)

    def draw(self):
        d = self.screen
        state = self.last_state = self.diagnostics.state
        d.box(0, 0, 640, 480, BG)
        title = "Icarus" if self.page is None else MENU[self.page][0]
        if self.detail is not None:
            title = self.detail[0]
        elif self.panels and self.page not in (CONSOLE, HELP):
            title = self.panels[-1][0]
            title = {"BLE Sniffers": "Sniffers", "Bluetooth Attacks": "Attacks"}.get(title, title)
        if self.page is None:
            self.draw_carousel()
        elif self.detail is not None:
            _, rows = self.detail
            for i, (label, value) in enumerate(rows[self.scroll:self.scroll + VISIBLE_ROWS]):
                y = 84 + i * 45
                d.text(label, 24, y + 7, 16, DIM, max_width=194)
                d.text(value, 238, y + 7, 16, TEXT, max_width=376)
                d.draw_line(24, y + 41, 616, y + 41, BORDER)
        elif self.keyboard:
            self.keyboard.draw(d, "Enter a diagnostic command" if self.text_target == "command" else "Filter observations")
        elif self.page == HELP:
            self.draw_list(self.help_rows(), self.help_cursor)
        elif self.command_picker:
            self.draw_list(tuple(COMMANDS.items()), self.command_index)
        elif self.page == CONSOLE:
            lines = self.console_view_lines(state)
            end = max(0, len(lines) - self.scroll)
            d.text(state.console_status or "Press A to choose a firmware command.", 24, 74, 15, DIM, max_width=590)
            for index, line in enumerate(lines[max(0, end - 9):end]):
                d.text(line, 24, 109 + index * 34, 16, TEXT, max_width=592)
        else:
            rows = self.menu_rows(state)
            cursor = min(self.cursor, len(rows) - 1)
            if self.panels and self.panels[-1][0] in ("Probe activity", "Packet Count"):
                d.rounded(20, 68, 600, 55, 15, (24, 27, 34))
                active = state.active_scan == "probe" and not self.probe_launch_error
                summary = self.probe_launch_error or state.probe_status or "Waiting for ESP32…"
                d.text(summary, 36, 79, 16, GREEN if active else DIM, max_width=565)
                total = 0 if self.probe_launch_error else sum(count for _, count in state.probe_counts)
                d.text(f"{total} reports · B Back", 36, 104, 13, DIM)
                if rows[0][2][0] != "none":
                    self.draw_list(rows, cursor, top=139, visible=6)
                else:
                    d.text(rows[0][0], 320, 210, 19, TEXT, align="center")
            else:
                if self.live_results:
                    d.text("LIVE / B to stop", 24, 62, 13, GREEN)
                self.draw_list(rows, cursor)

        self.draw_header(title, bool(state.fields))
        if self.notice:
            d.rounded(20, 409, 600, 32, 7, BG)
            d.text(self.notice, 32, 415, 15, TEXT, max_width=576)
