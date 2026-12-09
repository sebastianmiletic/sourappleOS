"""Sharky Pro's display-only TFT menu."""

from pathlib import Path

ART = Path(__file__).resolve().parent.parent / "quick-icons"
ENTRIES = (
    ("Display", "brightness", "640 × 480   /   IPS"),
    ("Battery", "battery", "Handheld power indicator"),
    ("System", "cpu", "sourappleOS   /   RG35XX Pro"),
    ("About", "home", "Sharky Pro   /   Display demo"),
    ("Return", "empty", ""),
)


class Sharky:
    def __init__(self, screen):
        self.screen = screen
        self.index = 0
        self.details = False

    def animating(self):
        return False

    def handle(self, key):
        if key in ("home", "back"):
            if self.details and key == "back":
                self.details = False
                return True
            return False
        if not self.details and key in ("up", "down"):
            self.index = (self.index + (1 if key == "down" else -1)) % len(ENTRIES)
        if key == "select":
            if self.index == len(ENTRIES) - 1:
                return False
            self.details = not self.details
        return True

    def draw(self):
        screen = self.screen
        screen.box(0, 0, 640, 480, (13, 18, 25))
        screen.box(12, 12, 616, 456, (102, 189, 214), frame=True)
        screen.box(13, 13, 614, 55, (23, 57, 72))
        screen.text("SHARKY PRO", 29, 22, 26, (205, 244, 250))
        screen.text("DISPLAY DEMO", 612, 30, 15, (166, 222, 234), align="right")
        if self.details:
            name, icon, value = ENTRIES[self.index]
            screen.image(ART / (icon + ".png"), 39, 113, 54, 54)
            screen.text(name, 112, 119, 26)
            screen.text(value, 112, 157, 17, (169, 209, 224))
        else:
            for index, (name, icon, _) in enumerate(ENTRIES):
                y = 85 + index * 64
                screen.box(24, y, 592, 52, (30, 81, 100) if index == self.index else (22, 31, 42))
                screen.image(ART / (icon + ".png"), 38, y + 10, 32, 32)
                screen.text(name, 90, y + 14, 20)
        screen.text("D-pad Navigate     A Select     B Back", 29, 432, 17, (162, 210, 225))
