"""Decorative, non-operational Bruce-style menu for the Sharky Pro display demo."""

import math

import display as gfx


PINK = (255, 100, 194)
PINK_DIM = (117, 54, 99)
INK = (8, 9, 17)
PANEL = (15, 17, 30)
TEXT = (255, 225, 244)
MUTED = (171, 143, 169)

# Labels and order follow the Bruce main menu. Selecting an item never launches a tool.
ENTRIES = (
    ("WiFi", "wifi"), ("BLE", "ble"), ("RF", "rf"), ("NRF24", "nrf"),
    ("LoRa", "lora"), ("FM", "fm"), ("IR", "ir"), ("Ethernet", "ethernet"),
    ("GPS", "gps"), ("RFID", "rfid"), ("Files", "files"), ("Scripts", "scripts"),
    ("Clock", "clock"), ("Others", "others"), ("WireTools", "wires"), ("Config", "config"),
)


class Sharky:
    def __init__(self, screen):
        self.screen = screen
        self.index = 0
        try:
            for name, size in (("sharky", 18), ("sharky-title", 44)):
                if not screen.epic_fonts.get(name):
                    font = gfx.open_font(b"/opt/muos/share/font/internal/Micro Knight Plus.ttf", size)
                    if font:
                        screen.epic_fonts[name] = font
        except (AttributeError, OSError):
            pass

    def animating(self):
        return False

    def handle(self, key):
        if key in ("home", "back"):
            return False
        if key in ("up", "left"):
            self.index = (self.index - 1) % len(ENTRIES)
        elif key in ("down", "right"):
            self.index = (self.index + 1) % len(ENTRIES)
        # A is deliberately a no-op: this screen is a visual demo, not a Bruce port.
        return True

    def draw(self):
        screen = self.screen
        name, symbol = ENTRIES[self.index]
        screen.box(0, 0, 640, 480, INK)
        screen.box(14, 14, 612, 452, PINK_DIM, frame=True)
        screen.box(18, 18, 604, 44, PANEL)
        screen.box(18, 18, 604, 44, PINK, frame=True)
        screen.text("BRUCE 1.0b", 29, 27, 20, PINK, face="sharky")
        screen.text("40%", 547, 29, 17, TEXT, face="sharky")
        self._battery(584, 27)

        screen.box(40, 74, 560, 338, PANEL)
        screen.box(40, 74, 560, 338, PINK, frame=True)
        screen.text("Main Menu", 58, 87, 15, MUTED, face="sharky")
        self._arrow(88, 236, -1)
        self._arrow(552, 236, 1)
        self._icon(symbol, 320, 216)
        screen.text(name, 320 - screen.text_width(name, "sharky-title") // 2, 335, 32, TEXT, face="sharky-title")

        # Static visual hints only; no menus, radios, networking, or device actions are wired.
        screen.draw_line(58, 431, 582, 431, PINK_DIM)
        screen.text("SHARKY PRO  /  UI DEMO", 30, 440, 13, MUTED)
        screen.text(f"{self.index + 1:02d} / {len(ENTRIES):02d}", 610, 440, 13, MUTED, align="right")

    def _battery(self, x, y):
        self.screen.box(x, y, 34, 17, TEXT, frame=True)
        self.screen.box(x + 34, y + 5, 4, 7, TEXT)
        self.screen.box(x + 3, y + 3, 12, 11, PINK)

    def _arrow(self, x, y, direction):
        screen = self.screen
        dx = 8 * direction
        screen.draw_line(x - dx, y - 14, x + dx, y, PINK)
        screen.draw_line(x + dx, y, x - dx, y + 14, PINK)

    def _icon(self, name, cx, cy):
        screen = self.screen
        if name == "wifi":
            for radius in (28, 54, 80):
                points = []
                for step in range(17):
                    angle = math.radians(225 + step * 90 / 16)
                    points.append((round(cx + math.cos(angle) * radius), round(cy + math.sin(angle) * radius)))
                for a, b in zip(points, points[1:]):
                    screen.draw_line(*a, *b, PINK)
            screen.box(cx - 6, cy + 27, 12, 12, PINK)
        elif name in ("ble", "rf", "nrf", "lora", "ethernet", "gps", "rfid", "files", "scripts", "clock", "others", "wires", "fm", "ir", "config"):
            self._pixel_mark(name, cx, cy)

    def _pixel_mark(self, name, cx, cy):
        screen = self.screen
        if name == "ble":
            screen.draw_line(cx - 24, cy - 70, cx + 24, cy - 28, PINK)
            screen.draw_line(cx + 24, cy - 28, cx - 24, cy + 14, PINK)
            screen.draw_line(cx - 24, cy + 14, cx + 24, cy + 56, PINK)
            screen.draw_line(cx + 24, cy + 56, cx, cy + 78, PINK)
            screen.draw_line(cx, cy - 72, cx + 24, cy - 50, PINK)
            screen.draw_line(cx + 24, cy - 50, cx - 24, cy - 8, PINK)
            screen.draw_line(cx - 24, cy - 8, cx, cy + 14, PINK)
            screen.draw_line(cx, cy - 72, cx, cy + 78, PINK)
        elif name == "clock":
            screen.box(cx - 63, cy - 63, 126, 126, PINK, frame=True)
            screen.draw_line(cx, cy - 38, cx, cy, PINK)
            screen.draw_line(cx, cy, cx + 30, cy + 18, PINK)
        elif name in ("files", "scripts", "config", "others"):
            screen.box(cx - 58, cy - 46, 116, 92, PINK, frame=True)
            if name == "files":
                screen.box(cx - 48, cy - 58, 54, 18, PINK)
            elif name == "scripts":
                screen.text("$_", cx - screen.text_width("$_", "sharky-title") // 2, cy - 18, 32, PINK, face="sharky-title")
            elif name == "config":
                for offset in (-27, 0, 27):
                    screen.draw_line(cx - 37, cy + offset, cx + 37, cy + offset, PINK)
                    screen.box(cx + offset - 4, cy + offset - 4, 8, 8, PANEL, frame=True)
            else:
                screen.box(cx - 19, cy - 19, 38, 38, PANEL, frame=True)
        elif name == "gps":
            screen.draw_line(cx, cy - 75, cx + 54, cy, PINK)
            screen.draw_line(cx + 54, cy, cx, cy + 75, PINK)
            screen.draw_line(cx, cy + 75, cx - 54, cy, PINK)
            screen.draw_line(cx - 54, cy, cx, cy - 75, PINK)
            screen.box(cx - 8, cy - 8, 16, 16, PINK)
        elif name == "rfid":
            for inset in (0, 18, 36):
                screen.box(cx - 62 + inset, cy - 62 + inset, 124 - inset * 2, 124 - inset * 2, PINK, frame=True)
        elif name in ("rf", "nrf", "lora", "ethernet", "fm", "ir", "wires"):
            screen.box(cx - 54, cy - 54, 108, 108, PINK, frame=True)
            if name in ("rf", "nrf", "lora", "ir"):
                for radius in (17, 35, 53):
                    screen.draw_line(cx - radius, cy, cx + radius, cy, PINK)
                    screen.draw_line(cx, cy - radius, cx, cy + radius, PINK)
            elif name == "ethernet":
                screen.box(cx - 25, cy - 20, 50, 54, PANEL, frame=True)
                for offset in (-14, 0, 14):
                    screen.draw_line(cx + offset, cy - 20, cx + offset, cy - 43, PINK)
            elif name == "fm":
                screen.draw_line(cx - 36, cy - 40, cx - 36, cy + 40, PINK)
                screen.draw_line(cx - 36, cy - 40, cx + 33, cy - 24, PINK)
                screen.box(cx + 23, cy - 26, 12, 55, PINK)
                screen.box(cx - 45, cy + 30, 18, 18, PINK)
            else:
                screen.draw_line(cx - 35, cy + 35, cx + 35, cy - 35, PINK)
                screen.draw_line(cx - 25, cy + 45, cx + 45, cy - 25, PINK)