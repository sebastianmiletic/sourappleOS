"""Icarus handheld interface for ESP32 discovery and read-only radio diagnostics."""

import csv
import io
import math
from pathlib import Path
from statistics import median
from textwrap import wrap
import time

from home_pins import atomic
from icarus_usb import COMMANDS, Diagnostics

BG = (10, 12, 16)
SURFACE = (18, 21, 28)
FOCUS = (26, 31, 41)
BORDER = (38, 44, 57)
TEXT = (230, 234, 242)
DIM = (138, 147, 166)
CYAN = (0, 213, 255)
GREEN = (53, 224, 123)
MENU = (
    ("Wi-Fi", "wifi"),
    ("Bluetooth", "bluetooth"),
    ("GPS", "gps"),
    ("Recon", "recon"),
    ("Device", "device"),
    ("Console", "console"),
    ("Help", "help"),
    ("Reboot", "reboot"),
)
TILE_ART = Path(__file__).resolve().parent.parent / "home-slide"
REDUCED_MOTION = Path("/opt/muos/config/settings/visual/reduce_motion")
SLIDE_SECONDS = .21
WIFI, BLUETOOTH, GPS, RECON, DEVICE, CONSOLE, HELP, REBOOT = range(len(MENU))
COMMAND_NAMES = tuple(COMMANDS)
RADIOS = {WIFI: "wifi", BLUETOOTH: "ble"}
REPORT_DIR = Path("/mnt/mmc/MUOS/diagnostics")
VISIBLE_ROWS = 7


def page_start(selection, count, visible=VISIBLE_ROWS):
    return max(0, min(selection - visible // 2, count - visible))


def channel_summary(observations):
    readings = {}
    for row in observations:
        if row.channel is not None:
            readings.setdefault(row.channel, []).append(row.rssi)
    return tuple((channel, len(signals), max(signals), median(signals))
                 for channel, signals in sorted(readings.items()))


class Sharky:
    frame_interval = .032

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
        self.channels = False
        self.notice = ""
        self.command_index = 0
        self.command_picker = False
        self.help_from_console = False
        self.cursor = 0
        self.detail = None
        self.reboot_confirm = False
        self.return_page = None

    def animating(self):
        return self.diagnostics.state is not self.last_state or (self.page is None and self.slide_started is not None)

    def slide_position(self, now):
        if self.slide_started is None:
            return self.slide_target
        phase = min(1, (now - self.slide_started) / SLIDE_SECONDS)
        if phase == 1:
            self.slide_started = None
            self.slide_target = self.selection
            return self.slide_target
        return self.slide_target + (self.slide_from - self.slide_target) * (1 - phase) ** 4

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
        mode = RADIOS.get(self.page)
        state = self.diagnostics.state
        if key == "home" or (key == "back" and self.page is None):
            return False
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
        if key in ("start", "back"):
            self.diagnostics.stop_scan()
            self.page = None
            self.scroll = 0
            self.notice = ""
            self.reboot_confirm = False
            self.return_page = None
        elif self.page is None:
            if key in ("up", "left", "down", "right"):
                step = 1 if key in ("down", "right") else -1
                self.move_focus(step)
            elif key == "select":
                self.page = self.selection
                self.slide_started = None
                self.slide_target = self.selection
                self.scroll = 0
                self.cursor = 0
                self.channels = False
                self.notice = ""
        elif key == "native" and self.page == DEVICE:
            self.diagnostics.refresh(step=1)
        elif key == "edit":
            self.export(mode, state)
        elif self.page not in (CONSOLE, HELP):
            rows = self.menu_rows(state)
            self.cursor = min(self.cursor, len(rows) - 1)
            if key in ("up", "down"):
                self.cursor = max(0, min(len(rows) - 1, self.cursor + (1 if key == "down" else -1)))
            elif key == "erase" and self.page == WIFI:
                self.activate(("channels",))
            elif key == "select":
                self.activate(rows[self.cursor][2])
        return True

    @staticmethod
    def observation_rows(mode, observations):
        return [(item.name, f"Ch {item.channel} · {item.rssi} dBm" if mode == "wifi" else f"{item.rssi} dBm",
                 ("observation", mode, item)) for item in observations]

    def menu_rows(self, state):
        mode = RADIOS.get(self.page)
        if mode:
            result = state.result(mode)
            rows = [("Stop discovery" if state.active_scan else "Start discovery", result.status or "Live inventory",
                     ("scan", mode))]
            if mode == "wifi":
                rows.append(("Access points" if self.channels else "Channel analysis", "Observed 2.4 GHz APs", ("channels",)))
                rows.append(("Current channel", "channel", ("command", "channel")))
            rows.extend((
                ("Firmware inventory", "list -a" if mode == "wifi" else "list -b",
                 ("command", "list -a" if mode == "wifi" else "list -b")),
                ("Export results", "CSV", ("export",)),
            ))
            if self.channels and mode == "wifi":
                rows.extend((f"Channel {channel}", f"{count} observed APs", ("detail", f"Channel {channel}",
                             (("Access points", str(count)), ("Strongest", f"{peak} dBm"), ("Median", f"{average:g} dBm"))))
                            for channel, count, peak, average in channel_summary(result.observations))
            else:
                rows.extend(self.observation_rows(mode, result.observations))
            return rows
        if self.page == RECON:
            rows = [
                ("Stop discovery" if state.active_scan else "Start combined discovery", "Wi-Fi then BLE", ("recon",)),
                ("Firmware Recon status", "recon status", ("command", "recon status")),
                ("Export combined results", "CSV", ("export",)),
            ]
            rows.extend(self.observation_rows("wifi", state.wifi.observations))
            rows.extend(self.observation_rows("ble", state.ble.observations))
            return rows
        if self.page == GPS:
            return [
                ("GPS status", "Unavailable", ("detail", "GPS status", (("Firmware target", "ESP32 LDDB"),
                    ("GPS support", "Disabled in the v1.21.1 LDDB build")))),
                ("GPS data and NMEA", "Unavailable", ("detail", "GPS data and NMEA", (("Requires", "GPS-enabled firmware and receiver"),))),
                ("POIs and geofences", "Unavailable", ("detail", "POIs and geofences", (("Requires", "GPS-enabled firmware and receiver"),))),
            ]
        if self.page == DEVICE:
            return [
                ("Firmware information", "info", ("command", "info")),
                ("Firmware settings", "settings · read only", ("command", "settings")),
                ("Serial protocol", "protocolinfo --machine", ("command", "protocolinfo --machine <transaction-id>")),
                ("Serial baud", f"{self.diagnostics.baud} baud", ("baud",)),
                ("Storage and backups", "SD card state", ("detail", "Storage and backups", (
                    ("SD card", dict(state.fields).get("SD Card", "Unavailable")),
                    ("SPIFFS backup and restore", "Require a mounted SD card")))),
                ("TFT brightness", "Unavailable", ("detail", "TFT brightness", (("ESP32 LDDB target", "No TFT support in this build"),))),
                *[(label, value, ("detail", label, ((label, value),))) for label, value in state.fields],
            ]
        if self.reboot_confirm:
            return [("Cancel", "Return to Reboot", ("cancel_reboot",)), ("Confirm reboot", "Restart the ESP32", ("reboot",))]
        return [("Restart ESP32", "Requires confirmation", ("confirm_reboot",))]

    def activate(self, action):
        kind, *args = action
        self.notice = ""
        state = self.diagnostics.state
        if kind == "scan":
            self.diagnostics.toggle_scan(args[0])
        elif kind == "channels":
            self.channels = not self.channels
        elif kind == "baud":
            self.diagnostics.refresh(step=1)
        elif kind == "command":
            self.notice = self.diagnostics.execute(args[0])
            if not self.notice:
                self.return_page, self.page = self.page, CONSOLE
                self.scroll = 0
        elif kind == "recon":
            if state.active_scan:
                self.diagnostics.stop_scan()
            else:
                self.notice = self.diagnostics.start_recon()
        elif kind == "export":
            self.export(RADIOS.get(self.page), state)
        elif kind == "observation":
            mode, item = args
            readout = state.result(mode)
            self.detail = (item.name, (("Type", "Wi-Fi access point" if mode == "wifi" else "BLE observation"),
                           ("Address", item.address or "Unavailable"), ("Signal", f"{item.rssi} dBm"),
                           ("Channel", str(item.channel) if item.channel is not None else "Unavailable"),
                           ("Source", "Firmware inventory" if "cache" in readout.status else "Discovery")))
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
            if key == "erase":
                self.page, self.help_from_console = CONSOLE, False
                return True
            if key == "select":
                self.page, self.command_picker, self.help_from_console = CONSOLE, True, False
                return True
        elif key == "erase":
            self.page, self.help_from_console, self.command_picker = HELP, True, False
            return True
        if self.page == HELP or self.command_picker:
            if key in ("up", "down"):
                self.command_index = (self.command_index + (-1 if key == "up" else 1)) % len(COMMAND_NAMES)
                return True
            if self.command_picker and key == "back":
                self.command_picker = False
                return True
            if self.command_picker and key == "select":
                self.notice = self.diagnostics.execute(COMMAND_NAMES[self.command_index])
                self.command_picker = False
                self.scroll = 0
                return True
            return False
        if key == "select":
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
        return tuple(part for line in cls.console_lines(state) for part in wrap(line, 62))

    def draw_carousel(self):
        d = self.screen
        position = self.slide_position(time.monotonic())
        first = math.floor(position)
        slots = range(first - 1, first + 3)
        for slot in sorted(slots, key=lambda value: -abs(value - position)):
            offset = slot - position
            if abs(offset) >= 1.75:
                continue
            focus = max(0, 1 - abs(offset))
            width = round(166 + 102 * focus)
            height = round(217 + 135 * focus)
            art = MENU[slot % len(MENU)][1]
            suffix = "" if abs(offset) <= .5 else "-side"
            d.image(TILE_ART / f"icarus-{art}{suffix}.png",
                    round(320 + 206 * offset - width / 2), 269 - height // 2, width, height)
        first_dot = 317 - (len(MENU) - 1) * 17 / 2
        for index in range(len(MENU)):
            d.rounded(round(first_dot + 17 * index), 430, 6, 6, 3, TEXT if index == self.selection else BORDER)

    def export(self, mode, state):
        try:
            if self.page == RECON and (state.wifi.observations or state.ble.observations):
                report = io.StringIO()
                entries = csv.writer(report)
                entries.writerow(("Radio", "Name", "Signal (dBm)", "Channel"))
                for radio, result in (("Wi-Fi", state.wifi), ("BLE", state.ble)):
                    for row in result.observations:
                        name = "'" + row.name if row.name.startswith(("=", "+", "-", "@")) else row.name
                        entries.writerow((radio, name, row.rssi, row.channel))
                path = REPORT_DIR / "icarus-recon.csv"
                atomic(path, report.getvalue())
            elif mode and state.result(mode).observations:
                report = io.StringIO()
                entries = csv.writer(report)
                if mode == "wifi" and self.channels:
                    entries.writerow(("Channel", "Observed access points", "Strongest (dBm)", "Median (dBm)"))
                    entries.writerows(channel_summary(state.wifi.observations))
                    path = REPORT_DIR / "icarus-channels.csv"
                else:
                    entries.writerow(("Name", "Signal (dBm)", "Channel"))
                    for row in state.result(mode).observations:
                        name = "'" + row.name if row.name.startswith(("=", "+", "-", "@")) else row.name
                        entries.writerow((name, row.rssi, row.channel))
                    path = REPORT_DIR / f"icarus-{mode}.csv"
                atomic(path, report.getvalue())
            elif self.page == CONSOLE and self.console_lines(state):
                path = REPORT_DIR / "icarus-console.txt"
                atomic(path, "\n".join(self.console_lines(state)) + "\n")
            elif self.page == DEVICE and state.fields:
                path = REPORT_DIR / "icarus-device.txt"
                atomic(path, "\n".join(state.lines + state.activity) + "\n")
            else:
                self.notice = "No results to export"
                return
            self.notice = f"Saved to MUOS/diagnostics/{path.name}"
        except OSError:
            self.notice = "Could not save the report"

    def draw(self):
        d = self.screen
        state = self.last_state = self.diagnostics.state
        mode = RADIOS.get(self.page)
        d.box(0, 0, 640, 480, BG)
        title = "Icarus" if self.page is None else MENU[self.page][0]
        if self.detail is not None:
            title = self.detail[0]
        elif mode == "wifi" and self.channels:
            title = "Wi-Fi channels"
        d.text(title, 22, 13, 24, TEXT, max_width=469)
        d.text(f"{self.diagnostics.baud} baud", 617, 19, 16, DIM, align="right")
        d.draw_line(22, 49, 618, 49, BORDER)
        d.rounded(22, 61, 596, 47, 10, SURFACE)
        d.box(37, 81, 8, 8, GREEN if state.fields else DIM)
        status = state.result(mode).status if mode and state.fields else ""
        if self.page == CONSOLE and state.fields:
            status = state.console_status
        elif self.page == RECON and state.fields:
            status = state.recon_status
        d.text(status or state.status, 56, 73, 18, TEXT, max_width=548)

        if self.page is None:
            self.draw_carousel()
        elif self.detail is not None:
            _, rows = self.detail
            for i, (label, value) in enumerate(rows[self.scroll:self.scroll + VISIBLE_ROWS]):
                y = 122 + i * 41
                d.rounded(22, y, 596, 36, 7, SURFACE)
                d.text(label, 36, y + 7, 16, DIM, max_width=194)
                d.text(value, 238, y + 7, 16, TEXT, max_width=364)
        elif self.page == HELP or self.command_picker:
            start = page_start(self.command_index, len(COMMAND_NAMES), 8)
            for index in range(start, min(start + 8, len(COMMAND_NAMES))):
                command = COMMAND_NAMES[index]
                y = 119 + (index - start) * 35
                if index == self.command_index:
                    d.rounded(22, y, 596, 32, 7, FOCUS)
                size = 13 if command.startswith("protocolinfo ") else 15
                d.text(command, 32, y + (7 if size == 13 else 5), size,
                       CYAN if index == self.command_index else TEXT, max_width=279)
                d.text(COMMANDS[command], 320, y + 7, 13, DIM, max_width=286)
            if self.page == HELP:
                d.text("GPS and SD functions require hardware this board does not report.", 26, 409, 14, DIM)
            d.text(f"{self.command_index + 1}/{len(COMMAND_NAMES)}", 617, 454, 14, DIM, align="right")
        elif self.page == CONSOLE:
            lines = self.console_view_lines(state)
            end = max(0, len(lines) - self.scroll)
            if not lines:
                d.text("Press A to choose a firmware command.", 26, 125, 16, DIM)
            for index, line in enumerate(lines[max(0, end - 9):end]):
                d.text(line, 26, 123 + index * 31, 16, CYAN if line.startswith("$ ") else TEXT, max_width=587)

        else:
            rows = self.menu_rows(state)
            cursor = min(self.cursor, len(rows) - 1)
            start = page_start(cursor, len(rows))
            for i, (label, note, _) in enumerate(rows[start:start + VISIBLE_ROWS]):
                y = 122 + i * 41
                active = i + start == cursor
                d.rounded(22, y, 586, 36, 7, FOCUS if active else SURFACE)
                d.text("›" if active else " ", 31, y + 3, 21, CYAN)
                d.text(label, 47, y + 7, 16, TEXT, max_width=349)
                d.text(note, 597, y + 8, 14, CYAN if active else DIM, align="right", max_width=190)
            if len(rows) > VISIBLE_ROWS:
                span = 7 * 41 - 5
                thumb = max(16, span * VISIBLE_ROWS // len(rows))
                y = 122 + (span - thumb) * start // (len(rows) - VISIBLE_ROWS)
                d.rounded(614, 122, 4, span, 2, BORDER)
                d.rounded(614, y, 4, thumb, 2, DIM)
            d.text(f"{cursor + 1}/{len(rows)}", 617, 454, 14, DIM, align="right")

        if self.notice:
            d.text(self.notice, 22, 425, 14, CYAN, max_width=596)
        d.draw_line(22, 447, 618, 447, BORDER)
        if self.detail is not None:
            hint = "B Back"
        elif self.page is None:
            hint = "Left / Right Browse    A Open    B Exit"
        elif self.page == HELP:
            hint = "D-pad Move    A Open in Console    B Back"
        elif self.page == CONSOLE and self.command_picker:
            hint = "D-pad Move    A Send    B Cancel    Y Help"
        elif self.page == CONSOLE:
            hint = "D-pad Scroll    A Commands    B Back    X Export    Y Help"
        else:
            hint = "D-pad Move    A Select    B Back"
            if mode or self.page == RECON:
                hint += "    X Export"
            if self.page == WIFI:
                hint += "    Y APs / Channels"
        d.text(hint, 22, 455, 15, DIM)
