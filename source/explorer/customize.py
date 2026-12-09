"""Edit the Home layout with a live preview of its tiles and header."""

import math
import os
import re
import subprocess
import time
from pathlib import Path

import display as gfx

HOME = Path(__file__).resolve().parent.parent / "home-slide"
TILES = ("Explore", "Favourites", "History", "Applications", "Search", "Balatro",
         "Mustard Terminal", "Sharky Pro", "Chlamydia", "OpenCloud")
ART = ("explore", "collection", "history", "apps", "search", "balatro", "terminal",
       "fishy", "chlamydia", "opencloud")
VISIBLE = [index for index in range(len(TILES)) if index != 4]
ICONS = ("Empty", "Clock", "Wi-Fi", "Battery icon", "Bluetooth", "Title",
         "Battery percentage", "Apple logo", "Battery and percentage")
DEFAULT_HEADER = [7, 1, 8]
USER_ART = Path("/mnt/mmc/MUOS/wallpapers")
STYLES = ("Classic", "Compact", "Bright neighbours", "Single card", "Compact bright")
HEADER_ART = ("empty", "clock", "wifi", "battery", "bluetooth", "title", "battery", "apple", "battery")
FONTS = ("Theme", "Bold", "Pixel")
OPTIONS = ("Wallpaper", "Tile style", "Header font")


class Customize:
    def __init__(self, screen):
        self.screen = screen
        self.row = 1
        self.tile = self.header_slot = self.option = 0
        self.grabbed_order = None
        self.popup = None
        self.choice = 0
        self.order = VISIBLE.copy()
        self.header = [-1, -1, -1]
        self.wallpapers = ["-", *sorted(p.name for p in (HOME / "wallpapers").glob("wall-*.png"))]
        self.wall = "-"
        self.style = self.font = 0
        self.message = ""
        self.capacity = gfx.battery()
        try:
            fields = dict(line.split(maxsplit=1) for line in (HOME / "layout.txt").read_text().splitlines())
            order = [idx for idx in dict.fromkeys(map(int, fields["order"].split())) if idx in VISIBLE]
            if order:
                self.order = order
                if int(fields.get("version", "1")) < 2 and VISIBLE[-1] not in self.order:
                    self.order.append(VISIBLE[-1])
            header = list(map(int, fields["header"].split()))
            if len(header) == 3 and all(0 <= item < len(ICONS) for item in header):
                self.header = header
            self.wall = fields["wall"] if fields["wall"] in self.wallpapers else "-"
            self.style = int(fields["style"]) % len(STYLES)
            self.font = int(fields["font"]) % len(FONTS)
        except (OSError, KeyError, ValueError):
            pass

    def animating(self):
        return self.row == 1 and self.popup is None

    def save(self):
        temporary = HOME / "layout.txt.new"
        payload = (
            "version 2\norder " + " ".join(map(str, self.order)) + "\n"
            + f"wall {self.wall}\nstyle {self.style}\nfont {self.font}\n"
            + "header " + " ".join(map(str, self.header)) + "\n"
        )
        try:
            with temporary.open("w") as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(HOME / "layout.txt")
            return True
        except OSError:
            self.message = "Could not save layout"
            return False

    def header_values(self):
        return self.header if self.header[0] >= 0 else DEFAULT_HEADER

    def set_icon(self, icon):
        header = list(self.header_values())
        slot, previous = self.header_slot, header[self.header_slot]
        for index, value in enumerate(header):
            if index != slot and icon and value == icon:
                header[index] = previous
        header[slot] = icon
        if 8 in header:
            for index, value in enumerate(header):
                if value in (3, 6):
                    if slot == index:
                        header[header.index(8)] = 0
                    else:
                        header[index] = 0
        self.header = header

    def popup_entries(self):
        if self.popup == "Header":
            return ICONS
        if self.popup == "Tiles":
            return tuple(f"{TILES[i]}     {'Shown' if i in self.order else 'Hidden'}" for i in VISIBLE)
        if self.popup == OPTIONS[0]:
            return tuple("Theme default" if w == "-" else Path(w).stem.removeprefix("wall-").split("-", 1)[-1]
                         for w in self.wallpapers)
        return STYLES if self.popup == OPTIONS[1] else FONTS

    def import_wallpapers(self):
        """Normalize user images to the size the native Home viewer accepts."""
        USER_ART.mkdir(parents=True, exist_ok=True)
        imported = 0
        for path in sorted(USER_ART.iterdir()):
            if not path.is_file() or path.suffix.casefold() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            if path.stat().st_size > 20 * 1024 * 1024:
                continue
            title = re.sub(r"[^A-Za-z0-9 _-]", "", path.stem)[:45].strip() or "Untitled"
            output = HOME / "wallpapers" / f"wall-Photo-{title}.png"
            candidate = output.with_suffix(".new.png")
            if not output.is_file():
                try:
                    subprocess.run(
                        ["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path),
                         "-frames:v", "1", "-vf", "scale=640:480:force_original_aspect_ratio=increase,crop=640:480",
                         str(candidate)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=7, check=True,
                    )
                    candidate.replace(output)
                    imported += 1
                except (OSError, subprocess.SubprocessError):
                    candidate.unlink(missing_ok=True)
        self.wallpapers = ["-", *sorted(p.name for p in (HOME / "wallpapers").glob("wall-*.png"))]
        self.message = f"Imported {imported} wallpapers" if imported else "Add images to MUOS/wallpapers, then press X"

    def handle_popup(self, key):
        if key == "edit" and self.popup == OPTIONS[0]:
            self.import_wallpapers()
            return
        entries = self.popup_entries()
        if key in ("up", "down", "left", "right"):
            step = {"left": -1, "right": 1, "up": -5, "down": 5}[key] if self.popup == OPTIONS[0] else (
                -1 if key in ("up", "left") else 1)
            self.choice = (self.choice + step) % len(entries)
        if key == "back":
            self.popup = None
        if key != "select":
            return
        if self.popup == "Header":
            self.set_icon(self.choice)
        elif self.popup == "Tiles":
            item = VISIBLE[self.choice]
            if item not in self.order:
                self.order.append(item)
            elif len(self.order) > 1:
                self.order.remove(item)
            self.tile = min(self.tile, len(self.order) - 1)
            return
        elif self.popup == OPTIONS[0]:
            self.wall = self.wallpapers[self.choice]
        elif self.popup == OPTIONS[1]:
            self.style = self.choice
        else:
            self.font = self.choice
        self.popup = None

    def handle(self, key):
        if self.popup:
            self.handle_popup(key)
            return True
        if key in ("home", "start"):
            self.grabbed_order = None
            return not self.save()
        if key == "back":
            if self.grabbed_order is None:
                return False
            self.order = self.grabbed_order
            self.grabbed_order = None
            self.tile = min(self.tile, len(self.order) - 1)
            return True
        if key == "erase" and self.grabbed_order is None:
            self.popup, self.choice = "Tiles", 0
        if key in ("up", "down") and self.grabbed_order is None:
            self.row = min(2, max(0, self.row + (-1 if key == "up" else 1)))
        if key in ("left", "right"):
            delta = -1 if key == "left" else 1
            if self.row == 0:
                self.header_slot = (self.header_slot + delta) % 3
            elif self.row == 2:
                self.option = (self.option + delta) % len(OPTIONS)
            else:
                target = min(len(self.order) - 1, max(0, self.tile + delta))
                if self.grabbed_order is not None:
                    self.order.insert(target, self.order.pop(self.tile))
                self.tile = target
        if key == "select":
            if self.row == 0:
                self.popup, self.choice = "Header", self.header_values()[self.header_slot]
            elif self.row == 2:
                self.popup = OPTIONS[self.option]
                self.choice = (self.wallpapers.index(self.wall), self.style, self.font)[self.option]
            else:
                self.grabbed_order = self.order.copy() if self.grabbed_order is None else None
        return True

    def draw(self):
        screen = self.screen
        wallpaper = self.wallpapers[self.choice] if self.popup == OPTIONS[0] else self.wall
        screen.box(0, 0, 640, 480, (35, 35, 35))
        if wallpaper != "-":
            screen.image(HOME / "wallpapers" / wallpaper, 0, 0, 640, 480)
        for index, value in enumerate(self.header_values()):
            if self.popup == "Header" and index == self.header_slot:
                value = self.choice
            x = (15, 244, 475)[index]
            if self.row == 0 and index == self.header_slot:
                screen.box(x - 4, 5, 152, 42, (105, 192, 227), frame=True)
            self.draw_icon(value, x + 4, 11)
            label = {0: "Add icon", 1: time.strftime("%I:%M %p").lstrip("0"),
                     5: "sourappleOS", 6: f"{self.capacity or 0}%", 8: f"{self.capacity or 0}%"}.get(value, "")
            if label:
                screen.text(label, x + 40, 14, 17)
        phase = time.monotonic() * 13
        for offset in ((0,) if self.style == 3 else (-1, 1, 0)):
            index = self.tile + offset
            if 0 <= index < len(self.order):
                suffix = ("-bright" if self.style in (2, 4) else "-side") if offset else ("-compact" if self.style in (1, 4) else "")
                width, height = (166, 217) if offset else ((230, 302) if self.style in (1, 4) else (268, 352))
                x = 320 + offset * (177 if self.style in (1, 4) else 206) - width // 2
                angle = math.sin(phase + index * 1.7) * (2.3 if offset else 1.6)
                screen.image(HOME / f"{ART[self.order[index]]}{suffix}.png", x, 230 - height // 2,
                             width, height, angle=angle)
        for i, name in enumerate(OPTIONS):
            x = 18 + i * 204
            screen.box(x, 398, 196, 33, (50, 97, 120) if self.row == 2 and self.option == i else (39, 43, 51))
            screen.text(name, x + 12, 404, 15)
        instructions = "A Pick up    Up Header    Down Appearance    Y Hide or show"
        if self.grabbed_order is not None:
            instructions = "D-pad Move    A Place    B Undo move"
        screen.text(self.message or instructions, 19, 439, 15)
        screen.text("Start Save    B Cancel", 620, 459, 13, align="right")
        if self.popup:
            self.draw_popup()

    def draw_icon(self, value, x, y):
        if value == 7:
            self.screen.image(HOME.parent / "wave-brand/wave-7.png", x, y, 44, 23)
        else:
            self.screen.image(HOME.parent / "quick-icons" / (HEADER_ART[value] + ".png"), x, y, 26, 26)

    def draw_popup(self):
        screen = self.screen
        entries = self.popup_entries()
        if self.popup == OPTIONS[0]:
            start = max(0, self.choice // 5 - 1) * 5
            screen.box(14, 84, 612, 308, (20, 24, 36))
            screen.box(14, 84, 612, 308, (83, 92, 116), frame=True)
            screen.text("Wallpaper", 28, 95, 20)
            for i in range(start, min(start + 15, len(entries))):
                row, col = divmod(i - start, 5)
                x, y = 28 + col * 119, 129 + row * 77
                chosen = i == self.choice
                screen.box(x, y, 108, 70, (126, 140, 171) if chosen else (40, 46, 62))
                if self.wallpapers[i] != "-":
                    screen.image(HOME / "wallpapers" / self.wallpapers[i], x + 2, y + 2, 104, 47)
                screen.text(entries[i], x + 6, y + 49, 13, max_width=100)
            screen.text(self.message or f"{self.choice+1}/{len(entries)}     A Choose     X Import     B Back", 28, 366, 15)
            return
        height = len(entries) * 33 + 81
        top = (480 - height) // 2
        screen.box(136, top, 368, height, (22, 31, 42))
        screen.box(136, top, 368, height, (67, 98, 119), frame=True)
        screen.text(self.popup, 152, top + 10, 20)
        for index, entry in enumerate(entries):
            y = top + 42 + 33 * index
            if index == self.choice:
                screen.box(147, y, 346, 31, (50, 97, 120))
            if self.popup == "Header":
                self.draw_icon(index, 157, y + 2)
            screen.text(entry, 196 if self.popup == "Header" else 156, y + 5, 17)
        screen.text("A Choose     B Back", 153, top + height - 29, 15)
