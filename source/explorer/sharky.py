"""Icarus handheld interface for ESP32 discovery and read-only radio diagnostics."""

import csv
import io
from pathlib import Path
from statistics import median

from home_pins import atomic
from icarus_usb import Diagnostics

BG = (10, 12, 16)
SURFACE = (18, 21, 28)
FOCUS = (26, 31, 41)
BORDER = (38, 44, 57)
TEXT = (230, 234, 242)
DIM = (138, 147, 166)
CYAN = (0, 213, 255)
GREEN = (53, 224, 123)
MENU = (
    ("Device", "Firmware, hardware and USB status", (77, 139, 255), "ID"),
    ("Wi-Fi", "Access points, channels and signal strength", GREEN, "RF"),
    ("Bluetooth", "BLE observations and signal strength", CYAN, "BT"),
    ("Console", "Serial diagnostics and export", (181, 123, 255), ">_"),
)
RADIOS = {1: "wifi", 2: "ble"}
REPORT_DIR = Path("/mnt/mmc/MUOS/diagnostics")


def channel_summary(observations):
    readings = {}
    for row in observations:
        if row.channel is not None:
            readings.setdefault(row.channel, []).append(row.rssi)
    return tuple((channel, len(signals), max(signals), median(signals))
                 for channel, signals in sorted(readings.items()))


class Sharky:
    def __init__(self, screen):
        self.screen = screen
        self.diagnostics = Diagnostics()
        self.last_state = None
        self.selection = 0
        self.page = None
        self.scroll = 0
        self.channels = False
        self.notice = ""

    def animating(self):
        return self.diagnostics.state is not self.last_state

    def close(self):
        self.diagnostics.close()

    def handle(self, key):
        mode = RADIOS.get(self.page)
        state = self.diagnostics.state
        if key == "home" or (key == "back" and self.page is None):
            return False
        if key in ("start", "back"):
            self.diagnostics.stop_scan()
            self.page = None
            self.scroll = 0
            self.notice = ""
        elif self.page is None:
            if key in ("up", "left", "down", "right"):
                step = 1 if key in ("down", "right") else -1
                self.selection = (self.selection + step) % len(MENU)
            elif key == "select":
                self.page = self.selection
                self.scroll = 0
        elif key in ("up", "down"):
            if mode == "wifi" and self.channels:
                count = len(channel_summary(state.wifi.observations))
            else:
                count = len(state.result(mode).observations) if mode else len(state.lines + state.activity)
            self.scroll = max(0, min(max(0, count - 7), self.scroll + (1 if key == "down" else -1)))
        elif key == "erase" and mode == "wifi":
            self.channels = not self.channels
            self.scroll = 0
            self.notice = ""
        elif key == "select":
            if mode:
                if not state.active_scan:
                    self.scroll = 0
                self.diagnostics.toggle_scan(mode)
            else:
                self.diagnostics.refresh()
            self.notice = ""
        elif key == "native" and self.page == 0:
            self.diagnostics.refresh(step=1)
        elif key == "edit":
            self.export(mode, state)
        return True

    def export(self, mode, state):
        try:
            if mode and state.result(mode).observations:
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
            elif not mode and state.fields:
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
        if mode == "wifi" and self.channels:
            title = "Wi-Fi channels"
        d.text(title, 22, 13, 24, TEXT)
        d.text(f"{self.diagnostics.baud} baud", 617, 19, 16, DIM, align="right")
        d.draw_line(22, 49, 618, 49, BORDER)
        d.rounded(22, 61, 596, 47, 10, SURFACE)
        d.box(37, 81, 8, 8, GREEN if state.fields else DIM)
        status = state.result(mode).status if mode and state.fields else ""
        d.text(status or state.status, 56, 73, 18, TEXT, max_width=548)

        if self.page is None:
            d.text("ESP32 MARAUDER CONTROLLER", 22, 124, 14, CYAN)
            for index, (name, note, tint, icon) in enumerate(MENU):
                y = 151 + index * 67
                active = index == self.selection
                d.rounded(22, y, 596, 59, 10, tint if active else SURFACE)
                if active:
                    d.rounded(23, y + 1, 594, 57, 9, FOCUS)
                d.text(icon, 43, y + 16, 19, tint)
                d.text(name, 88, y + 5, 19, TEXT)
                d.text(note, 88, y + 32, 14, DIM)
                d.text("›", 590, y + 15, 21, tint)
        elif mode == "wifi" and self.channels:
            channels = channel_summary(state.wifi.observations)
            d.text("Observed access points · 2.4 GHz", 33, 119, 15, DIM)
            if not channels:
                d.text("Press A to scan for access points.", 33, 151, 17, DIM)
            for index, (channel, count, peak, average) in enumerate(channels[self.scroll:self.scroll + 7]):
                y = 145 + index * 39
                d.rounded(22, y, 596, 35, 7, SURFACE)
                d.text(f"Ch {channel}", 34, y + 7, 17, TEXT)
                d.text(f"{count} APs", 128, y + 8, 15, CYAN)
                d.text(f"Peak {peak} dBm", 276, y + 8, 15, DIM)
                d.text(f"Median {average:g} dBm", 603, y + 8, 15, DIM, align="right")
        elif mode:
            results = state.result(mode).observations
            if not results:
                d.text("Waiting for observations…" if state.active_scan == mode else "Press A to start a scan.", 22, 129, 17, DIM)
            for index, item in enumerate(results[self.scroll:self.scroll + 7]):
                y = 122 + index * 42
                d.rounded(22, y, 596, 37, 7, SURFACE)
                d.text(item.name, 34, y + 7, 17, TEXT, max_width=253)
                d.text(item.address, 295, y + 9, 13, DIM, max_width=150)
                if item.channel is not None:
                    d.text(f"Ch {item.channel}", 450, y + 8, 15, DIM)
                d.box(508, y + 16, 33, 4, BORDER)
                d.box(508, y + 16, max(1, min(33, (item.rssi + 100) * 33 // 60)), 4, CYAN)
                d.text(f"{item.rssi} dBm", 605, y + 8, 14, CYAN, align="right")
        elif self.page == 0:
            for index, (label, value) in enumerate(state.fields):
                y = 130 + index * 45
                d.rounded(22, y - 4, 596, 39, 8, SURFACE)
                d.text(label, 34, y + 3, 16, DIM)
                d.text(value, 216, y + 1, 18, TEXT, max_width=380)
        else:
            lines = (*reversed(state.activity), *state.lines)
            for index, line in enumerate(lines[self.scroll:self.scroll + 7]):
                d.text(line, 26, 123 + index * 39, 16, TEXT, max_width=587)

        if self.notice:
            d.text(self.notice, 22, 425, 14, CYAN, max_width=596)
        d.draw_line(22, 447, 618, 447, BORDER)
        if mode:
            action = "Stop" if state.active_scan else "Scan"
            hint = f"D-pad Scroll    A {action}    B Back    X Export"
            if mode == "wifi":
                hint += "    Y " + ("APs" if self.channels else "Channels")
        elif self.page is None:
            hint = "D-pad Move    A Open    B Exit"
        else:
            hint = "A Refresh    B Back    X Export"
            if self.page == 0:
                hint += "    SELECT Baud"
        d.text(hint, 22, 455, 15, DIM)
