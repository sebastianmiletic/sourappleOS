"""Icarus handheld interface for ESP32 discovery and read-only radio diagnostics."""

import csv
import io
import math
from pathlib import Path
from statistics import median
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
    ("Device", "device"),
    ("Wi-Fi", "wifi"),
    ("Bluetooth", "bluetooth"),
    ("Console", "console"),
    ("Help", "help"),
)
TILE_ART = Path(__file__).resolve().parent.parent / "home-slide"
REDUCED_MOTION = Path("/opt/muos/config/settings/visual/reduce_motion")
SLIDE_SECONDS = .21
CONSOLE, HELP = 3, 4
COMMAND_NAMES = tuple(COMMANDS)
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
        if self.page in (CONSOLE, HELP) and self.handle_console(key):
            return True
        if key in ("start", "back"):
            self.diagnostics.stop_scan()
            self.page = None
            self.scroll = 0
            self.notice = ""
        elif self.page is None:
            if key in ("up", "left", "down", "right"):
                step = 1 if key in ("down", "right") else -1
                self.move_focus(step)
            elif key == "select":
                self.page = self.selection
                self.slide_started = None
                self.slide_target = self.selection
                self.scroll = 0
                self.notice = ""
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
            count = len(self.console_lines(self.diagnostics.state))
            self.scroll = max(0, min(max(0, count - 9), self.scroll + (1 if key == "up" else -1)))
        else:
            return False
        return True

    @staticmethod
    def console_lines(state):
        return state.console or (*state.lines, *state.activity)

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
        for index in range(len(MENU)):
            d.rounded(283 + 17 * index, 430, 6, 6, 3, TEXT if index == self.selection else BORDER)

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
            elif self.page == CONSOLE and self.console_lines(state):
                path = REPORT_DIR / "icarus-console.txt"
                atomic(path, "\n".join(self.console_lines(state)) + "\n")
            elif self.page == 0 and state.fields:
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
        if self.page == CONSOLE and state.fields:
            status = state.console_status
        d.text(status or state.status, 56, 73, 18, TEXT, max_width=548)

        if self.page is None:
            self.draw_carousel()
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
        elif self.page == HELP or self.command_picker:
            for index, command in enumerate(COMMAND_NAMES):
                y = 119 + index * 35
                if index == self.command_index:
                    d.rounded(22, y, 596, 32, 7, FOCUS)
                size = 13 if command.startswith("protocolinfo ") else 15
                d.text(command, 32, y + (7 if size == 13 else 5), size,
                       CYAN if index == self.command_index else TEXT, max_width=279)
                d.text(COMMANDS[command], 320, y + 7, 13, DIM, max_width=286)
            if self.page == HELP:
                d.text("GPS and SD functions require hardware this board does not report.", 26, 409, 14, DIM)
        elif self.page == CONSOLE:
            lines = self.console_lines(state)
            end = max(0, len(lines) - self.scroll)
            if not lines:
                d.text("Press A to choose a firmware command.", 26, 125, 16, DIM)
            for index, line in enumerate(lines[max(0, end - 9):end]):
                d.text(line, 26, 123 + index * 31, 16, CYAN if line.startswith("$ ") else TEXT, max_width=587)

        if self.notice:
            d.text(self.notice, 22, 425, 14, CYAN, max_width=596)
        d.draw_line(22, 447, 618, 447, BORDER)
        if mode:
            action = "Stop" if state.active_scan else "Scan"
            hint = f"D-pad Scroll    A {action}    B Back    X Export"
            if mode == "wifi":
                hint += "    Y " + ("APs" if self.channels else "Channels")
        elif self.page is None:
            hint = "Left / Right Browse    A Open    B Exit"
        elif self.page == HELP:
            hint = "D-pad Move    A Open in Console    B Back"
        elif self.page == CONSOLE and self.command_picker:
            hint = "D-pad Move    A Send    B Cancel    Y Help"
        elif self.page == CONSOLE:
            hint = "D-pad Scroll    A Commands    B Back    X Export    Y Help"
        else:
            hint = "A Refresh    B Back    X Export"
            if self.page == 0:
                hint += "    SELECT Baud"
        d.text(hint, 22, 455, 15, DIM)
