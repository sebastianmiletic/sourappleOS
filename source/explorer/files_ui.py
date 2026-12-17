"""Controller-driven browsing and storage usage for the handheld's SD cards."""

import os
from pathlib import Path
import shutil
import stat
from textwrap import wrap

BG = (15, 19, 28)
SURFACE = (25, 32, 46)
FOCUS = (45, 62, 87)
EDGE = (55, 68, 91)
TEXT = (238, 243, 251)
MUTED = (169, 183, 207)
ACCENT = (176, 209, 248)
ICONS = Path(__file__).resolve().parent.parent / "quick-icons"
VISIBLE = 8
TEXT_TYPES = {".txt", ".md", ".log", ".ini", ".cfg", ".json", ".lua", ".sh", ".xml", ".csv", ".yaml", ".yml"}


def mounts():
    known = {"/mnt/mmc": "SD1 · System and library", "/mnt/sdcard": "SD2 · Removable storage"}
    found = []
    for line in Path("/proc/mounts").read_text().splitlines():
        fields = line.split()
        if len(fields) > 2 and fields[1] in known:
            found.append((Path(fields[1]), known[fields[1]], fields[2]))
    return sorted(found)


def size(amount):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{amount} B"
        amount /= 1024


class Files:
    def __init__(self, screen):
        self.screen = screen
        self.tab = 0
        self.disk = 0
        self.path = None
        self.index = 0
        self.hidden = False
        self.entries = []
        self.details = None
        self.scroll = 0
        self.message = ""
        self.reload()

    def animating(self):
        return False

    def reload(self):
        try:
            self.volumes = mounts()
        except OSError:
            self.volumes = []
        if not self.volumes:
            self.path, self.entries = None, []
            return
        self.disk %= len(self.volumes)
        root = self.volumes[self.disk][0]
        if self.path is None or not self.path.is_relative_to(root):
            self.path = root
        self.entries = []
        try:
            with os.scandir(self.path) as current:
                self.entries = sorted(
                    [(Path(entry.path), entry.is_dir(follow_symlinks=False), entry.is_symlink()) for entry in current
                     if self.hidden or not entry.name.startswith(".")],
                    key=lambda item: (not item[1], item[0].name.casefold()))
        except OSError:
            self.message = "Folder unavailable"
        self.index = min(self.index, max(0, len(self.entries) - 1))

    def describe(self, path, folder, symlink):
        try:
            info = path.lstat()
            lines = ["Folder" if folder else "Symbolic link" if symlink else size(info.st_size), "",
                     *wrap(str(path), 67)]
            if stat.S_ISREG(info.st_mode) and path.suffix.casefold() in TEXT_TYPES:
                descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(descriptor, "rb") as source:
                    data = source.read(8193)
                lines.extend(["", "Preview", ""])
                for line in data[:8192].decode("utf-8", errors="replace").splitlines():
                    lines.extend(wrap(line.expandtabs(4), 67) or [""])
                if len(data) > 8192:
                    lines.extend(["", "Preview limited to 8 KiB"])
            self.details = path.name, lines
        except OSError:
            self.details = path.name, ["File unavailable"]
        self.scroll = 0

    def handle(self, key):
        if self.details:
            if key == "back":
                self.details = None
            elif key in ("up", "down"):
                self.scroll = max(0, min(self.scroll + (1 if key == "down" else -1),
                                         len(self.details[1]) - 12))
            return True
        if key in ("prev_tab", "next_tab"):
            self.tab = 1 - self.tab
            self.message = ""
            self.reload()
        elif key == "back":
            if self.tab:
                self.tab = 0
            elif self.path and self.path != self.volumes[self.disk][0]:
                selected = self.path
                self.path = self.path.parent
                self.message = ""
                self.reload()
                self.index = next((index for index, entry in enumerate(self.entries) if entry[0] == selected), 0)
            else:
                return False
        elif key == "start":
            self.message = ""
            self.reload()
        elif self.tab:
            if key in ("up", "down") and self.volumes:
                self.disk = (self.disk + (1 if key == "down" else -1)) % len(self.volumes)
            elif key == "select" and self.volumes:
                self.path, self.index = self.volumes[self.disk][0], 0
                self.tab = 0
                self.reload()
        elif key == "erase":
            self.hidden = not self.hidden
            self.message = "Hidden files shown" if self.hidden else "Hidden files hidden"
            self.reload()
        elif self.entries:
            if key in ("up", "down"):
                self.index = max(0, min(self.index + (1 if key == "down" else -1), len(self.entries) - 1))
            elif key in ("select", "edit"):
                path, folder, symlink = self.entries[self.index]
                if key == "select" and folder and path.resolve().is_relative_to(self.volumes[self.disk][0].resolve()):
                    self.path, self.index = path, 0
                    self.message = ""
                    self.reload()
                else:
                    self.describe(path, folder, symlink)
        return True

    def draw(self):
        d = self.screen
        d.box(0, 0, 640, 480, BG)
        d.text("File Explorer", 24, 19, 27, TEXT)
        for index, label in enumerate(("Files", "Storage")):
            x = 423 + index * 99
            d.rounded(x, 20, 94, 33, 8, FOCUS if self.tab == index else SURFACE)
            d.text(label, x + 47, 26, 15, ACCENT if self.tab == index else MUTED, align="center")
        d.box(24, 63, 592, 1, EDGE)
        if self.details:
            title, lines = self.details
            d.text(title, 24, 81, 23, TEXT, max_width=592)
            for index, line in enumerate(lines[self.scroll:self.scroll + 12]):
                d.text(line, 25, 123 + index * 24, 15, MUTED, max_width=590)
            hint = "Up / Down Scroll     B Back"
        elif self.tab:
            for index, (path, label, fs) in enumerate(self.volumes):
                y = 83 + index * 121
                d.rounded(24, y, 592, 106, 11, FOCUS if index == self.disk else SURFACE)
                d.text(label, 41, y + 10, 20, TEXT)
                d.text(fs.upper(), 600, y + 13, 14, MUTED, align="right")
                try:
                    total, used, free = shutil.disk_usage(path)
                    amount = min(558, round(558 * used / max(1, total)))
                    d.rounded(41, y + 49, 558, 7, 3, EDGE)
                    if amount:
                        d.rounded(41, y + 49, amount, 7, min(3, amount // 2), ACCENT)
                    d.text(f"{size(used)} used · {size(free)} free", 41, y + 70, 16, TEXT)
                    d.text(size(total) + " total", 598, y + 70, 16, MUTED, align="right")
                except OSError:
                    d.text("Storage unavailable", 41, y + 53, 16, MUTED)
            if not self.volumes:
                d.text("No mounted SD cards", 24, 100, 18, MUTED)
            hint = "L1 / R1 Tabs     A Browse card     Start Refresh     B Back"
        else:
            title = "No mounted SD cards"
            if self.path:
                root = self.volumes[self.disk][0]
                relative = self.path.relative_to(root)
                title = f"SD{1 if root.name == 'mmc' else 2} / " + (str(relative) if relative.parts else "")
            d.text(title, 24, 79, 19, TEXT, max_width=590)
            top = max(0, min(self.index - 3, len(self.entries) - VISIBLE))
            for index, (path, folder, symlink) in enumerate(self.entries[top:top + VISIBLE], top):
                y = 116 + (index - top) * 37
                if self.index == index:
                    d.rounded(24, y, 592, 34, 7, FOCUS)
                d.image(ICONS / ("load.png" if folder else "save.png"), 34, y + 8, 17, 17)
                d.text(path.name, 63, y + 5, 17, TEXT, max_width=450)
                detail = "Folder" if folder else "Link" if symlink else path.suffix[1:].upper()
                d.text(detail, 602, y + 8, 13, MUTED, align="right", max_width=80)
            if not self.entries and self.path:
                d.text("This folder is empty", 24, 124, 17, MUTED)
            hint = "L1 / R1 Tabs     A Open     X Details     Y Hidden     B Back"
        d.box(24, 424, 592, 1, EDGE)
        if self.message and not self.details:
            d.text(self.message, 24, 432, 13, MUTED)
        d.text(hint, 24, 453, 14, MUTED)
