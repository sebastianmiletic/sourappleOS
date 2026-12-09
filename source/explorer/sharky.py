"""Decorative, non-operational Bruce main-menu visual for Sharky Pro."""

import math

import display as gfx


PINK = (255, 100, 194)
INK = (8, 9, 17)
TEXT = (255, 225, 244)

# Order follows Bruce's MainMenu::begin(); selection is purely decorative.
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
            for name, size in (("sharky", 20), ("sharky-title", 44)):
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
        # A/select is deliberately a no-op: this is not a Bruce firmware port.
        return True

    def draw(self):
        screen = self.screen
        name, symbol = ENTRIES[self.index]
        screen.box(0, 0, 640, 480, INK)

        # Bruce's main-menu display: a framed 16:9 canvas, status bar, carousel icon,
        # side arrows and a pixel-font title. Black letterboxing suits the 4:3 handheld.
        screen.box(16, 69, 608, 342, PINK, frame=True)
        screen.text("BRUCE 1.0b", 28, 82, 20, PINK, face="sharky")
        screen.text("40%", 516, 82, 20, TEXT, face="sharky")
        self._battery(560, 80)
        self._line(18, 126, 622, 126, PINK, 2)

        self._arrow(58, 299, -1)
        self._arrow(582, 299, 1)
        self._icon(symbol, 320, 222)
        title_width = screen.text_width(name, "sharky-title")
        screen.text(name, 320 - title_width // 2, 362, 44, TEXT, face="sharky-title")

    def _line(self, x1, y1, x2, y2, tint=PINK, width=5):
        # SDL_RenderDrawLine is one pixel wide; Bruce's TFT strokes scale up with its UI.
        dx, dy = x2 - x1, y2 - y1
        length = max(1.0, math.hypot(dx, dy))
        nx, ny = -dy / length, dx / length
        for offset in range(-(width // 2), width // 2 + 1):
            self.screen.draw_line(round(x1 + nx * offset), round(y1 + ny * offset),
                                  round(x2 + nx * offset), round(y2 + ny * offset), tint)

    def _battery(self, x, y):
        self.screen.box(x, y, 48, 25, TEXT, frame=True)
        self.screen.box(x + 48, y + 7, 5, 11, TEXT)
        self.screen.box(x + 4, y + 4, 18, 17, PINK)

    def _arrow(self, x, y, direction):
        dx = 10 * direction
        self._line(x - dx, y - 15, x + dx, y, PINK, 5)
        self._line(x + dx, y, x - dx, y + 15, PINK, 5)

    def _icon(self, name, cx, cy):
        if name == "wifi":
            dot_y = cy + 34
            for radius in (30, 62, 94):
                points = []
                for step in range(17):
                    angle = math.radians(225 + step * 90 / 16)
                    points.append((round(cx + math.cos(angle) * radius),
                                   round(dot_y + math.sin(angle) * radius)))
                for a, b in zip(points, points[1:]):
                    self._line(*a, *b, PINK, 5)
            self.screen.box(cx - 7, dot_y - 7, 14, 14, PINK)
        else:
            self._pixel_mark(name, cx, cy)

    def _pixel_mark(self, name, cx, cy):
        if name == "ble":
            points = ((cx, cy - 72), (cx + 25, cy - 50), (cx - 25, cy - 8),
                      (cx + 25, cy + 35), (cx, cy + 62))
            for a, b in zip(points, points[1:]):
                self._line(*a, *b)
            self._line(cx, cy - 72, cx, cy + 62)
            self._line(cx, cy - 8, cx - 25, cy - 29)
        elif name == "clock":
            self.screen.box(cx - 66, cy - 66, 132, 132, PINK, frame=True)
            self._line(cx, cy - 40, cx, cy)
            self._line(cx, cy, cx + 34, cy + 20)
        elif name in ("files", "scripts", "config", "others"):
            self.screen.box(cx - 65, cy - 50, 130, 100, PINK, frame=True)
            if name == "files":
                self.screen.box(cx - 52, cy - 64, 61, 19, PINK)
            elif name == "scripts":
                label = "$_"
                width = self.screen.text_width(label, "sharky-title")
                self.screen.text(label, cx - width // 2, cy - 23, 32, PINK, face="sharky-title")
            elif name == "config":
                for offset in (-28, 0, 28):
                    self._line(cx - 40, cy + offset, cx + 40, cy + offset)
                    self.screen.box(cx + offset - 5, cy + offset - 5, 10, 10, INK, frame=True)
            else:
                self.screen.box(cx - 20, cy - 20, 40, 40, INK, frame=True)
        elif name == "gps":
            for a, b in (((cx, cy - 76), (cx + 56, cy)),
                         ((cx + 56, cy), (cx, cy + 76)),
                         ((cx, cy + 76), (cx - 56, cy)),
                         ((cx - 56, cy), (cx, cy - 76))):
                self._line(*a, *b)
            self.screen.box(cx - 8, cy - 8, 16, 16, PINK)
        elif name == "rfid":
            for inset in (0, 20, 40):
                self.screen.box(cx - 68 + inset, cy - 68 + inset,
                                136 - inset * 2, 136 - inset * 2, PINK, frame=True)
        else:
            self.screen.box(cx - 60, cy - 60, 120, 120, PINK, frame=True)
            if name in ("rf", "nrf", "lora", "ir"):
                for radius in (20, 40, 60):
                    self._line(cx - radius, cy, cx + radius, cy)
                    self._line(cx, cy - radius, cx, cy + radius)
            elif name == "ethernet":
                self.screen.box(cx - 28, cy - 25, 56, 60, INK, frame=True)
                for offset in (-16, 0, 16):
                    self._line(cx + offset, cy - 25, cx + offset, cy - 50)
            elif name == "fm":
                self._line(cx - 40, cy - 45, cx - 40, cy + 45)
                self._line(cx - 40, cy - 45, cx + 38, cy - 27)
                self.screen.box(cx + 28, cy - 30, 13, 58, PINK)
                self.screen.box(cx - 50, cy + 33, 20, 20, PINK)
            elif name == "wires":
                self._line(cx - 40, cy + 40, cx + 40, cy - 40)
                self._line(cx - 30, cy + 52, cx + 52, cy - 30)
