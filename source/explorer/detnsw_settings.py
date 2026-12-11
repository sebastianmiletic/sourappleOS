"""Controller input form opened by the detnsw entry in the Wi-Fi scan."""
import threading

from detnsw import connect

KEYS = (
    ("1234567890", "qwertyuiop", "asdfghjkl@", "zxcvbnm.-_"),
    ("!@#$%^&*()", "QWERTYUIOP", "ASDFGHJKL+", "ZXCVBNM=?/"),
    ("[]{}<>;:'\"", ".,_-~`|\\?!", "0123456789", "ABCDEFGHI␣"),
)
FIELDS = ("Username", "Password", "RADIUS server", "CA certificate", "Connect")


class DetnswSettings:
    def __init__(self, screen):
        self.screen = screen
        self.values = ["", "", "", "/mnt/mmc/MUOS/network/detnsw-ca.pem"]
        self.focus = self.row = self.column = self.layer = 0
        self.editing = False
        self.job = None
        self.message = ""

    def animating(self):
        return self.job is not None

    def join(self):
        try:
            username, password, domain, cert = self.values
            connect(username, password, cert, domain)
            self.message = "Connected to detnsw"
        except (OSError, RuntimeError, ValueError) as error:
            self.message = str(error)
        finally:
            self.values[1] = ""

    def handle(self, key):
        if self.job is not None and self.job.is_alive():
            return True
        if self.editing:
            if key == "back" or key == "start":
                self.editing = False
            elif key == "edit":
                self.values[self.focus] = self.values[self.focus][:-1]
            elif key == "erase":
                self.layer = (self.layer + 1) % len(KEYS)
            elif key in ("up", "down"):
                self.row = (self.row + (1 if key == "down" else -1)) % 4
            elif key in ("left", "right"):
                self.column = (self.column + (1 if key == "right" else -1)) % 10
            elif key == "select" and len(self.values[self.focus]) < 128:
                symbol = KEYS[self.layer][self.row][self.column]
                self.values[self.focus] += " " if symbol == "␣" else symbol
            return True
        if key == "back":
            return False
        if key in ("up", "down"):
            self.focus = (self.focus + (1 if key == "down" else -1)) % len(FIELDS)
        if key == "select":
            self.message = ""
            if self.focus < len(self.values):
                self.editing = True
            else:
                self.message = "Connecting…"
                self.job = threading.Thread(target=self.join, daemon=True)
                self.job.start()
        return True

    def draw(self):
        if self.job is not None and not self.job.is_alive():
            self.job = None
        d = self.screen
        d.box(0, 0, 640, 480, (18, 22, 32))
        d.text("detnsw", 32, 25, 26)
        d.draw_line(32, 67, 608, 67, (70, 78, 97))
        if self.editing:
            label = FIELDS[self.focus]
            value = self.values[self.focus]
            d.text(label, 34, 89, 20)
            d.box(32, 122, 576, 47, (42, 50, 67))
            d.text(("•" * min(36, len(value))) if self.focus == 1 else value[-45:], 48, 135, 20, max_width=544)
            for row, keys in enumerate(KEYS[self.layer]):
                for column, symbol in enumerate(keys):
                    x, y = 32 + 58 * column, 189 + 54 * row
                    tint = (75, 88, 124) if (row, column) == (self.row, self.column) else (33, 40, 56)
                    d.box(x, y, 53, 47, tint)
                    d.text(symbol, x + 19, y + 11, 20)
            d.text("A Type   X Delete   Y Characters   Start Done", 32, 437, 17)
            return
        for index, label in enumerate(FIELDS):
            y = 86 + 57 * index
            d.box(32, y, 576, 47, (65, 77, 108) if self.focus == index else (33, 40, 56))
            d.text(label, 49, y + 12, 20)
            if index < len(self.values):
                value = self.values[index]
                d.text("•" * min(22, len(value)) if index == 1 else value, 589, y + 14, 17,
                       align="right", max_width=345)
        if self.message:
            d.text(self.message, 34, 389, 17, max_width=570)
        d.text("A Select     B Back", 32, 437, 17)
