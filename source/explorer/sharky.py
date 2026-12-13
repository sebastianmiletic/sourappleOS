"""Controller navigation for Icarus's decorative Bruce-style menus."""

import math
from pathlib import Path
import time

import display as gfx
from home_pins import atomic
from icarus_usb import Diagnostics, bridges


PINK = (255, 100, 194)
INK = (8, 9, 17)
TEXT = (255, 225, 244)
SELECTED = (64, 23, 55)
FRAME_TIME = .060
INTRO_ART = Path(__file__).with_name("icarus-intro")

# Order follows Bruce's MainMenu::begin(); selection is purely decorative.
ENTRIES = (
    ("WiFi", "wifi"), ("BLE", "ble"), ("RF", "rf"), ("NRF24", "nrf"),
    ("LoRa", "lora"), ("FM", "fm"), ("IR", "ir"), ("Ethernet", "ethernet"),
    ("GPS", "gps"), ("RFID", "rfid"), ("Files", "files"), ("Scripts", "scripts"),
    ("Clock", "clock"), ("Others", "others"), ("WireTools", "wires"), ("Config", "config"),
)

# Static captions for the display preview. Submenus never dispatch tool actions.
SUBMENUS = {
    "wifi": ("Connect to WiFi", "WiFi AP", "Disconnect WiFi", "Network information", "Settings"),
    "ble": ("BLE Devices", "Device Information", "Bluetooth Settings"),
    "rf": ("Frequency", "Scan Preview", "Saved Signals", "Radio Settings"),
    "nrf": ("Channels", "Channel Preview", "Radio Settings"),
    "lora": ("Frequency", "Messages", "Message History", "Radio Settings"),
    "fm": ("Frequency", "Presets", "Station Information"),
    "ir": ("Remote Library", "Saved Remotes", "Receiver Preview"),
    "ethernet": ("Connection Status", "IP Information", "Ethernet Settings"),
    "gps": ("GPS Info", "Coordinates", "Saved Routes"),
    "rfid": ("Tag Info", "Saved Tags", "Tag Types", "Reader Settings"),
    "files": ("SD Card", "LittleFS", "Storage Info"),
    "scripts": ("SD Card", "LittleFS", "Script Library"),
    "clock": ("Clock", "Set Time", "Time Zone"),
    "others": ("QR Codes", "Timer", "Calculator", "About"),
    "wires": ("Pinout", "Bus Info", "Device Preview"),
    "config": ("Display & UI", "LED Config", "Audio Config", "System Config", "Power"),
}

CONFIG_PAGES = {
    "Display & UI": ("Brightness", "Dim Time", "Orientation", "Menu Layout", "UI Color", "UI Theme"),
    "LED Config": ("LED Color", "LED Effect", "LED Brightness"),
    "Audio Config": ("Sound Volume",),
    "System Config": ("Date & Time", "Device Information"),
    "Power": ("Battery Information", "Power Options"),
}


class Sharky:
    frame_interval = .025

    def __init__(self, screen):
        self.screen = screen
        self.index = 0
        self.row = None
        self.config_page = None
        self.intro = sorted(INTRO_ART.glob("*.png"))
        self.intro_frame = None
        self.intro_started = None
        self.diagnostics = Diagnostics() if bridges() else None
        self.diagnostic_state = None
        self.log_view = False
        self.log_scroll = 0
        self.notice = ""
        if hasattr(gfx, "open_font"):
            pixel_face = b"/opt/muos/share/font/internal/Micro Knight Plus.ttf"
            for name, size in (("sharky", 27), ("sharky-title", 62), ("sharky-row", 34)):
                if name not in screen.epic_fonts:
                    font = gfx.open_font(pixel_face, size)
                    if font:
                        screen.epic_fonts[name] = font

    def _rows(self):
        return CONFIG_PAGES[self.config_page] if self.config_page else SUBMENUS[ENTRIES[self.index][1]]

    def animating(self):
        # Draw once after the last frame to reveal the carousel on time.
        return bool(self.intro or (self.diagnostics and self.diagnostics.state is not self.diagnostic_state))

    def close(self):
        if self.diagnostics:
            self.diagnostics.close()
            self.diagnostics = None

    def handle(self, key):
        self.intro = []
        if self.diagnostics:
            if key == "home":
                return False
            if key == "back":
                self.close()
            elif key in ("left", "right"):
                self.log_view = key == "right"
            elif key == "start":
                self.log_view = False
            elif key in ("up", "down") and self.log_view:
                limit = max(0, len(self.diagnostics.state.lines) - 10)
                self.log_scroll = max(0, min(limit, self.log_scroll + (1 if key == "down" else -1)))
            elif key in ("select", "native"):
                self.notice = ""
                self.diagnostics.refresh(step=int(key == "native"))
            elif key == "edit" and self.diagnostics.state.fields:
                try:
                    report = Path("/mnt/mmc/MUOS/diagnostics/icarus-device.txt")
                    atomic(report, "\n".join(self.diagnostics.state.lines) + "\n")
                    self.notice = "Saved to MUOS/diagnostics/icarus-device.txt"
                except OSError:
                    self.notice = "Could not save the report"
            return True
        if key == "start":
            self.log_view = False
            self.log_scroll = 0
            self.notice = ""
            self.diagnostics = Diagnostics()
            return True
        if key == "home" or (key == "back" and self.row is None):
            return False
        if self.row is not None:
            rows = self._rows()
            if key == "back" or (key == "select" and self.row == len(rows)):
                if self.config_page:
                    self.row = SUBMENUS["config"].index(self.config_page)
                    self.config_page = None
                else:
                    self.row = None
            elif key in ("up", "left"):
                self.row = (self.row - 1) % (len(rows) + 1)
            elif key in ("down", "right"):
                self.row = (self.row + 1) % (len(rows) + 1)
            elif key == "select" and not self.config_page and rows[self.row] in CONFIG_PAGES:
                self.config_page = rows[self.row]
                self.row = 0
            return True
        if key in ("up", "left"):
            self.index = (self.index - 1) % len(ENTRIES)
        elif key in ("down", "right"):
            self.index = (self.index + 1) % len(ENTRIES)
        elif key == "select":
            self.row = 0
        return True

    def draw(self):
        screen = self.screen
        if self.intro:
            now = time.monotonic()
            if self.intro_started is None:
                self.intro_started = now
            index = int(max(0, now - self.intro_started - .10) / FRAME_TIME)
            if index < len(self.intro):
                path = self.intro[index]
                if self.intro_frame is not None and self.intro_frame != path:
                    screen.release_image(self.intro_frame)
                self.intro_frame = path
                screen.box(0, 0, 640, 480, (0, 0, 0))
                screen.image(path, 0, 0, 640, 480)
                screen.text("ICARUS", 28, 22, 27, PINK, face="sharky")
                return
            self.intro = []
        if self.intro_frame is not None:
            screen.release_image(self.intro_frame)
            self.intro_frame = None
        if self.diagnostics:
            self.draw_diagnostics()
            return
        name, symbol = ENTRIES[self.index]
        screen.box(0, 0, 640, 480, INK)

        screen.box(10, 10, 620, 460, PINK, frame=True)
        title = "ICARUS" if self.row is None else f"ICARUS / {self.config_page or name}"
        screen.text(title, 28, 22, 27, PINK, face="sharky")
        self._line(11, 65, 628, 65, PINK, 1)
        self._line(11, 419, 628, 419, PINK, 1)
        if self.row is not None:
            rows = self._rows() + ("Back",)
            for index, label in enumerate(rows):
                y = 74 + index * 48
                selected = index == self.row
                if selected:
                    screen.box(22, y, 596, 44, SELECTED)
                    screen.box(22, y, 596, 44, PINK, frame=True)
                    screen.text(">", 36, y + 4, 34, PINK, face="sharky-row")
                screen.text(label, 77, y + 4, 34, TEXT, face="sharky-row")
                if label in CONFIG_PAGES:
                    screen.text(">", 595, y + 4, 34, PINK, face="sharky-row", align="right")
            hint = "D-pad Move     A Open     B Back" if symbol == "config" and not self.config_page else "D-pad Move     B Back"
            screen.text(hint, 28, 432, 27, PINK, face="sharky")
            return
        self._arrow(62, 224, -1)
        self._arrow(578, 224, 1)
        self._icon(symbol, 320, 213)
        screen.text(name, 320, 327, 62, TEXT, face="sharky-title", align="center")
        screen.text("A Open   START USB   B Exit", 28, 432, 27, PINK, face="sharky")

    def draw_diagnostics(self):
        screen = self.screen
        state = self.diagnostics.state
        if state is not self.diagnostic_state:
            self.log_scroll = 0
        self.diagnostic_state = state
        screen.box(0, 0, 640, 480, INK)
        screen.text("ICARUS / USB", 26, 20, 27, PINK, face="sharky")
        screen.text(f"{self.diagnostics.baud} baud", 614, 23, 17, TEXT, align="right")
        self._line(26, 60, 614, 60, PINK, 1)
        screen.text(state.status, 26, 78, 21, TEXT, max_width=586)
        for x, name, active in ((26, "Device", not self.log_view), (151, "Serial log", self.log_view)):
            if active:
                screen.box(x, 121, 121, 34, SELECTED)
            screen.text(name, x + 12, 127, 17, PINK if active else TEXT)
        if self.log_view:
            for index, line in enumerate(state.lines[self.log_scroll:self.log_scroll + 10]):
                screen.text(line, 29, 171 + index * 22, 15, TEXT, max_width=580)
        else:
            if state.fields:
                for index, (name, value) in enumerate(state.fields):
                    y = 177 + index * 40
                    screen.text(name, 30, y, 17, PINK)
                    screen.text(value, 224, y - 2, 20, TEXT, max_width=380)
            else:
                screen.text("Firmware information appears here after identification.", 30, 176, 17, TEXT, max_width=580)
        if self.notice:
            screen.text(self.notice, 26, 402, 16, TEXT, max_width=590)
        self._line(26, 433, 614, 433, PINK, 1)
        screen.text("D-pad Navigate    A Refresh    B Back    SELECT Baud    X Export", 26, 449, 15, TEXT)

    def _line(self, x1, y1, x2, y2, tint=PINK, width=5):
        # SDL_RenderDrawLine is one pixel wide; Bruce's TFT strokes scale up with its UI.
        dx, dy = x2 - x1, y2 - y1
        length = max(1.0, math.hypot(dx, dy))
        nx, ny = -dy / length, dx / length
        for offset in range(-(width // 2), width // 2 + 1):
            self.screen.draw_line(round(x1 + nx * offset), round(y1 + ny * offset),
                                  round(x2 + nx * offset), round(y2 + ny * offset), tint)

    def _arrow(self, x, y, direction):
        dx = 10 * direction
        self._line(x - dx, y - 15, x + dx, y, PINK, 5)
        self._line(x + dx, y, x - dx, y + 15, PINK, 5)

    def _icon(self, name, cx, cy):
        scale = 1.42

        def art_line(x1, y1, x2, y2, tint=PINK, width=5):
            self._line(cx + round((x1 - cx) * scale), cy + round((y1 - cy) * scale),
                       cx + round((x2 - cx) * scale), cy + round((y2 - cy) * scale),
                       tint, round(width * scale))

        def art_box(x, y, width, height, tint, frame=False):
            self.screen.box(cx + round((x - cx) * scale), cy + round((y - cy) * scale),
                            round(width * scale), round(height * scale), tint, frame=frame)

        if name == "wifi":
            dot_y = cy + 34
            for radius in (30, 62, 94):
                points = []
                for step in range(17):
                    angle = math.radians(225 + step * 90 / 16)
                    points.append((round(cx + math.cos(angle) * radius),
                                   round(dot_y + math.sin(angle) * radius)))
                for a, b in zip(points, points[1:]):
                    art_line(*a, *b, PINK, 5)
            art_box(cx - 7, dot_y - 7, 14, 14, PINK)
        else:
            self._pixel_mark(name, cx, cy, art_line, art_box)

    def _pixel_mark(self, name, cx, cy, art_line, art_box):
        if name == "ble":
            points = ((cx, cy - 72), (cx + 25, cy - 50), (cx - 25, cy - 8),
                      (cx + 25, cy + 35), (cx, cy + 62))
            for a, b in zip(points, points[1:]):
                art_line(*a, *b)
            art_line(cx, cy - 72, cx, cy + 62)
            art_line(cx, cy - 8, cx - 25, cy - 29)
        elif name == "clock":
            art_box(cx - 66, cy - 66, 132, 132, PINK, frame=True)
            art_line(cx, cy - 40, cx, cy)
            art_line(cx, cy, cx + 34, cy + 20)
        elif name in ("files", "scripts", "config", "others"):
            art_box(cx - 65, cy - 50, 130, 100, PINK, frame=True)
            if name == "files":
                art_box(cx - 52, cy - 64, 61, 19, PINK)
            elif name == "scripts":
                self.screen.text("$_", cx, cy - 36, 62, PINK, face="sharky-title", align="center")
            elif name == "config":
                for offset in (-28, 0, 28):
                    art_line(cx - 40, cy + offset, cx + 40, cy + offset)
                    art_box(cx + offset - 5, cy + offset - 5, 10, 10, INK, frame=True)
            else:
                art_box(cx - 20, cy - 20, 40, 40, INK, frame=True)
        elif name == "gps":
            for a, b in (((cx, cy - 76), (cx + 56, cy)),
                         ((cx + 56, cy), (cx, cy + 76)),
                         ((cx, cy + 76), (cx - 56, cy)),
                         ((cx - 56, cy), (cx, cy - 76))):
                art_line(*a, *b)
            art_box(cx - 8, cy - 8, 16, 16, PINK)
        elif name == "rfid":
            for inset in (0, 20, 40):
                art_box(cx - 68 + inset, cy - 68 + inset,
                                136 - inset * 2, 136 - inset * 2, PINK, frame=True)
        else:
            art_box(cx - 60, cy - 60, 120, 120, PINK, frame=True)
            if name in ("rf", "nrf", "lora", "ir"):
                for radius in (20, 40, 60):
                    art_line(cx - radius, cy, cx + radius, cy)
                    art_line(cx, cy - radius, cx, cy + radius)
            elif name == "ethernet":
                art_box(cx - 28, cy - 25, 56, 60, INK, frame=True)
                for offset in (-16, 0, 16):
                    art_line(cx + offset, cy - 25, cx + offset, cy - 50)
            elif name == "fm":
                art_line(cx - 40, cy - 45, cx - 40, cy + 45)
                art_line(cx - 40, cy - 45, cx + 38, cy - 27)
                art_box(cx + 28, cy - 30, 13, 58, PINK)
                art_box(cx - 50, cy + 33, 20, 20, PINK)
            elif name == "wires":
                art_line(cx - 40, cy + 40, cx + 40, cy - 40)
                art_line(cx - 30, cy + 52, cx + 52, cy - 30)
