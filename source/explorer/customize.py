"""Edit the Home layout with a live preview of its tiles and header."""

import math
import json
import os
import re
import subprocess
import time
from pathlib import Path
from collections import deque
from threading import Lock, Thread

import display as gfx
from home_pins import CORE, DEFAULT, VERSION, atomic, layout, order_values, records, tile_art, tile_label

HOME = Path(__file__).resolve().parent.parent / "home-slide"
TILES = ("Explore", "Favourites", "History", "Applications", "Search", "Balatro",
         "Mustard Terminal", "Icarus", "Clamidia", "OpenCloud")
ART = ("explore", "collection", "history", "apps", "search", "balatro", "terminal",
       "fishy", "chlamydia", "opencloud")
VISIBLE = [index for index in range(len(TILES)) if index != 4]
ICONS = ("Clear region", "Clock", "Wi-Fi signal", "Battery icon", "Bluetooth", "Title",
         "Battery percentage", "SourApple logo", "Battery + percentage")
DEFAULT_HEADER = [[7], [1], [8]]
HEADER_KEYS = ("header-left", "header-center", "header-right")
USER_ART = Path("/mnt/mmc/MUOS/wallpapers")
EDITOR_FOCUS = Path("/run/muos/sourapple-editor-focus")
STYLES = ("Classic", "Compact", "Bright neighbours", "Single card", "Compact bright",
          "Icons only", "Top-left icons", "Centred icons")
ICON_LOOKS = {5: "icon-only", 6: "icon-corner", 7: "icon-center"}
HEADER_ART = ("empty", "clock", "wifi-3", "battery", "bluetooth", "title", "battery", "apple", "battery")
FONTS = ("Theme", "Noto Sans", "Departure Mono", "Micro Knight", "Orbitron", "EB Garamond",
         "Comic Relief", "Atkinson", "Inter", "Oswald", "Josefin Sans", "Raleway", "Topaz")
FONT_FILES = ("Noto Sans", "Noto Sans", "Departure Mono", "Micro Knight Plus", "Orbitron",
              "EB Garamond", "Comic Relief", "Atkinson Hyperlegible",
              "Inter", "Oswald", "Josefin Sans", "Raleway", "Topaz")
FONT_SIZE_VALUES = (0, *range(12, 33, 2))
FONT_SIZES = ("Theme default", *(f"{size} px" for size in FONT_SIZE_VALUES[1:]))
OPTIONS = ("Wallpaper", "Tile style", "Font style", "Font size")
WALL_COLLECTIONS = {
    "Live": {"Live"}, "Stars": {"Stars"}, "Dithered": {"Dither"},
    "Terminal": {"Terminal"}, "Balatro": {"Balatro"}, "Games": {"Games", "Racing"},
    "Cars": {"Cars"}, "JDM": {"JDM"}, "Photos": {"Photo", "Image"},
}


class Customize:
    def __init__(self, screen):
        self.screen = screen
        self.row = 1
        self.tile = self.header_slot = self.option = 0
        self.grabbed_order = None
        self.popup = None
        self.choice = 0
        self.collection = 0
        self.folder_picker = False
        self.preview_mode = 0
        self.pins = records()
        self.order = DEFAULT.copy()
        self.header = [group.copy() for group in DEFAULT_HEADER]
        self.header_custom = False
        self._preview_lock = Lock()
        self._preview_pending = deque()
        self._preview_worker = None
        self.reload_wallpapers()
        self.wall = "-"
        self.style = self.font = self.font_size = 0
        self.color = "232323"
        self.message = ""
        self.capacity = gfx.battery()
        try:
            fields = layout()
            self.order = order_values(fields, self.pins)
            if "header" in fields:  # Read existing three-icon layouts without losing their choices.
                legacy = list(map(int, fields["header"].split()))
                if len(legacy) == 3 and all(0 <= item < len(ICONS) for item in legacy):
                    self.header = [[item] if item else [] for item in legacy]
                    self.header_custom = True
            for index, key in enumerate(HEADER_KEYS):
                if key in fields:
                    values = [] if fields[key] in ("", "-") else list(map(int, fields[key].split()))
                    self.header[index] = [item for item in dict.fromkeys(values) if 1 <= item < len(ICONS)][:4]
                    self.header_custom = True
            self.wall = fields.get("wall", "-")
            if self.wall not in self.wallpapers:
                self.wall = "-"
            if re.fullmatch(r"[0-9a-fA-F]{6}", fields.get("color", "")):
                self.color = fields["color"]
            self.style = int(fields.get("style", "0")) % len(STYLES)
            self.font = int(fields.get("font", "0")) % len(FONTS)
            self.font_size = int(fields.get("font_size", "0"))
            if self.font_size not in FONT_SIZE_VALUES:
                self.font_size = 0
        except (OSError, KeyError, ValueError):
            pass
        try:
            active_tile = int(EDITOR_FOCUS.read_text())
            self.tile = self.order.index(active_tile)
        except (OSError, ValueError):
            pass

    def preview_font(self):
        size = self.font_size or 20
        if self.font == 0 and not self.font_size:
            return None
        path = Path("/opt/muos/share/font/internal") / (FONT_FILES[self.font] + ".ttf")
        return self.screen.font_face(path, size)

    def animating(self):
        return ((self.row == 1 and self.popup is None)
                or (self.preview_mode and self.wall_choices()[self.choice].startswith("wall-Live-")
                    and gfx.read("/opt/muos/config/settings/visual/reduce_motion", "0") != "1"))

    def save(self):
        temporary = HOME / "layout.txt.new"
        payload = (
            f"version {VERSION}\norder " + " ".join(map(str, self.order)) + "\n"
            + f"wall {self.wall}\ncolor {self.color}\nstyle {self.style}\nfont {self.font}\nfont_size {self.font_size}\n"
            + "".join(f"{key} {' '.join(map(str, group)) if group else '-'}\n"
                     for key, group in zip(HEADER_KEYS, self.header))
        )
        try:
            with temporary.open("w") as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(HOME / "layout.txt")
            try:
                EDITOR_FOCUS.write_text(str(self.order[self.tile]))
            except OSError:
                pass
            return True
        except OSError:
            self.message = "Could not save layout"
            return False

    def header_values(self):
        return self.header if self.header_custom else DEFAULT_HEADER

    def set_icon(self, icon):
        self.header = [group.copy() for group in self.header_values()]
        self.header_custom = True
        group = self.header[self.header_slot]
        self.message = ""
        if icon == 0:
            group.clear()
            return
        if icon in group:
            group.remove(icon)
            return
        if len(group) >= 4:
            self.message = "A region can show up to four items"
            return
        for other in self.header:
            if icon in other:
                other.remove(icon)
            if icon == 8:
                other[:] = [item for item in other if item not in (3, 6)]
            elif icon in (3, 6):
                other[:] = [item for item in other if item != 8]
        group.append(icon)

    def tile_choices(self):
        return [*DEFAULT, *self.pins]

    def reload_wallpapers(self):
        self.wallpapers = ["-", *sorted(p.name for p in (HOME / "wallpapers").glob("wall-*.png"))]
        try:
            saved = json.loads((HOME / "wallpaper-favourites.json").read_text())
            self.wall_favourites = [w for w in dict.fromkeys(saved) if isinstance(w, str) and w in self.wallpapers]
        except (OSError, ValueError, TypeError):
            self.wall_favourites = []

    def toggle_wall_favourite(self, wall):
        if wall in self.wall_favourites:
            self.wall_favourites.remove(wall)
            self.message = "Removed from Favourites"
        else:
            self.wall_favourites.append(wall)
            self.message = "Added to Favourites"
        atomic(HOME / "wallpaper-favourites.json", json.dumps(self.wall_favourites))
        self.choice = max(0, min(self.choice, len(self.wall_choices()) - 1))
        if not self.wall_choices():
            self.preview_mode = 0

    def grouped_wallpapers(self):
        key = (id(self.wallpapers), len(self.wallpapers), self.wallpapers[-1], tuple(self.wall_favourites))
        if getattr(self, "_wall_group_key", None) == key:
            return self._wall_groups
        groups = {"All": self.wallpapers, "Favourites": self.wall_favourites.copy()}
        for name, prefixes in WALL_COLLECTIONS.items():
            choices = [w for w in self.wallpapers if w != "-" and w.split("-")[1] in prefixes]
            if choices:
                groups[name] = choices
        imported = {}
        for wall in self.wallpapers:
            if not wall.startswith("wall-Dharmx_"):
                continue
            prefix = wall.split("-", 2)[1]
            label = prefix.removeprefix("Dharmx_").replace("_", " ").title()
            imported.setdefault(label, []).append(wall)
        for label, choices in sorted(imported.items()):
            existing = next((name for name in groups if name not in ("All", "Favourites") and name.casefold() == label.casefold()), label)
            if existing in ("All", "Favourites"):
                existing += " Collection"
            groups.setdefault(existing, []).extend(choices)
        self._wall_group_key = key
        self._wall_groups = groups
        return groups

    def collections(self):
        return tuple(self.grouped_wallpapers())

    def wall_choices(self):
        groups = self.grouped_wallpapers()
        return groups[self.collections()[self.collection]]

    @staticmethod
    def wall_name(wall, grouped=False):
        if wall == "-":
            return "Theme default"
        name = Path(wall).stem.removeprefix("wall-")
        if name.startswith("Dharmx_"):
            name = name.split("-", 1)[-1].rsplit("-", 1)[0]
            return name.replace("-", " ").replace("_", " ")
        return (name.split("-", 1)[-1] if grouped else name).replace("-", " ").replace("_", " ")

    @staticmethod
    def preview_path(wall):
        source = HOME / "wallpapers" / wall
        cached = HOME / ".wallpaper-previews" / wall
        try:
            if cached.is_file() and cached.stat().st_mtime_ns >= source.stat().st_mtime_ns:
                return cached
        except OSError:
            pass
        return source

    def queue_previews(self):
        if not hasattr(gfx, "make_wallpaper_preview"):
            return
        with self._preview_lock:
            self._preview_pending = deque(w for w in self.wall_choices() if w != "-")
            if self._preview_worker is None and self._preview_pending:
                self._preview_worker = Thread(target=self.build_previews, daemon=True, name="wallpaper-previews")
                self._preview_worker.start()

    def build_previews(self):
        cache = HOME / ".wallpaper-previews"
        try:
            cache.mkdir(exist_ok=True)
        except OSError:
            with self._preview_lock:
                self._preview_worker = None
            return
        while True:
            with self._preview_lock:
                if not self._preview_pending:
                    self._preview_worker = None
                    return
                wall = self._preview_pending.popleft()
            source = HOME / "wallpapers" / wall
            if self.preview_path(wall) != source:
                continue
            target = cache / wall
            temporary = target.with_suffix(".pending")
            try:
                if gfx.make_wallpaper_preview(source, temporary):
                    temporary.replace(target)
            except OSError:
                pass
            finally:
                temporary.unlink(missing_ok=True)
            time.sleep(.012)

    def stop_previews(self):
        with self._preview_lock:
            self._preview_pending.clear()

    def close(self):
        self.stop_previews()
        with self._preview_lock:
            worker = self._preview_worker
        if worker is not None:
            worker.join()

    def popup_entries(self):
        if self.popup == "Header":
            chosen = self.header_values()[self.header_slot]
            return tuple(("✓ " if icon in chosen else "  ") + name for icon, name in enumerate(ICONS))
        if self.popup == "Tiles":
            return tuple(f"{tile_label(i, self.pins)}     {'Shown' if i in self.order else 'Hidden'}" for i in self.tile_choices())
        if self.popup == OPTIONS[0]:
            return tuple(self.wall_name(wall, self.collection > 0) for wall in self.wall_choices())
        if self.popup == OPTIONS[1]:
            return STYLES
        if self.popup == OPTIONS[2]:
            return FONTS
        return FONT_SIZES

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
        self.reload_wallpapers()
        self.message = f"Imported {imported} wallpapers" if imported else "Add images to MUOS/wallpapers, then press X"

    def handle_popup(self, key):
        if self.popup == OPTIONS[0]:
            if self.folder_picker:
                if key in ("up", "down", "left", "right"):
                    delta = {"up": -4, "down": 4, "left": -1, "right": 1}[key]
                    self.collection = (self.collection + delta) % len(self.collections())
                elif key == "select":
                    self.folder_picker = False
                    self.choice = 0
                    self.message = ""
                    self.queue_previews()
                elif key == "back":
                    self.popup = None
                    self.folder_picker = False
                elif key == "edit":
                    self.import_wallpapers()
                    self.collection = min(self.collection, len(self.collections()) - 1)
                return
            if key == "back" and not self.preview_mode:
                self.folder_picker = True
                self.stop_previews()
                self.message = ""
                return
            if key == "start" and self.wall_choices():
                self.toggle_wall_favourite(self.wall_choices()[self.choice])
                return
            if key == "edit":
                self.import_wallpapers()
                self.choice = max(0, min(self.choice, len(self.wall_choices()) - 1))
                return
            if key in ("prev_tab", "next_tab"):
                self.collection = (self.collection + (-1 if key == "prev_tab" else 1)) % len(self.collections())
                self.choice = 0
                self.preview_mode = 0
                self.queue_previews()
                return
            if key == "erase" and self.wall_choices():
                self.preview_mode = (self.preview_mode + 1) % 3
                return
            if key == "back" and self.preview_mode:
                self.preview_mode = 0
                return
        entries = self.popup_entries()
        if not entries:
            return
        if key in ("up", "down", "left", "right"):
            step = {"left": -1, "right": 1, "up": -3, "down": 3}[key] if self.popup == OPTIONS[0] else (
                -1 if key in ("up", "left") else 1)
            self.choice = (self.choice + step) % len(entries)
        if key == "back":
            self.popup = None
        if key != "select":
            return
        if self.popup == "Header":
            self.set_icon(self.choice)
            return  # A toggles several items; B closes the picker.
        elif self.popup == "Tiles":
            item = self.tile_choices()[self.choice]
            if item not in self.order:
                self.order.append(item)
            elif item not in CORE:
                self.order.remove(item)
            self.tile = min(self.tile, len(self.order) - 1)
            return
        elif self.popup == OPTIONS[0]:
            self.wall = self.wall_choices()[self.choice]
            self.preview_mode = 0
            self.stop_previews()
        elif self.popup == OPTIONS[1]:
            self.style = self.choice
        elif self.popup == OPTIONS[2]:
            self.font = self.choice
        else:
            self.font_size = FONT_SIZE_VALUES[self.choice]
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
        if key == "edit" and self.row == 1 and self.grabbed_order is None:
            item = self.order[self.tile]
            if item in CORE:
                self.message = "This tile is required"
            else:
                self.order.remove(item)
                self.tile = min(self.tile, len(self.order) - 1)
                self.message = f"Removed {tile_label(item, self.pins)}"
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
                self.popup, self.choice = "Header", 0
            elif self.row == 2:
                self.popup = OPTIONS[self.option]
                self.collection = 0
                self.folder_picker = self.option == 0
                if self.folder_picker:
                    self.reload_wallpapers()
                self.choice = (self.wallpapers.index(self.wall), self.style, self.font, FONT_SIZE_VALUES.index(self.font_size))[self.option]
            else:
                self.grabbed_order = self.order.copy() if self.grabbed_order is None else None
        return True

    def draw(self):
        screen = self.screen
        wallpaper = (self.wall_choices()[self.choice]
                     if self.popup == OPTIONS[0] and self.preview_mode and self.wall_choices() else self.wall)
        tint = tuple(bytes.fromhex(self.color))
        screen.box(0, 0, 640, 480, tint)
        if wallpaper != "-":
            screen.image(HOME / "wallpapers" / wallpaper, 0, 0, 640, 480)
            if wallpaper.startswith("wall-Live-"):
                shift = 0
                if self.preview_mode and gfx.read("/opt/muos/config/settings/visual/reduce_motion", "0") != "1":
                    shift = round(48 * math.sin(time.monotonic() * .46))
                screen.image(HOME / "live" / wallpaper.removeprefix("wall-Live-"), -64 + shift, 160, 768, 126)
        if self.popup == OPTIONS[0] and self.preview_mode == 0:
            self.draw_popup()
            return
        if self.preview_mode == 1:
            screen.rounded(18, 420, 604, 44, 10, (20, 24, 36))
            screen.text(self.wall_name(wallpaper, self.collection > 0), 31, 431, 17, max_width=350)
            screen.text("A Choose   Y Home preview", 606, 433, 15, align="right")
            return
        for region, values in enumerate(self.header_values()):
            left = (14, 228, 443)[region]
            if self.preview_mode != 2 and self.row == 0 and region == self.header_slot:
                screen.box(left, 5, 183, 42, (105, 192, 227), frame=True)
            if not values and self.preview_mode != 2 and self.row == 0 and region == self.header_slot:
                screen.text("Add items", left + 12, 12, 15)
            clock_formats = ("%I:%M %p", "%H:%M", "%d/%m %I:%M %p", "%d/%m %H:%M",
                             "%m/%d %I:%M %p", "%m/%d %H:%M")
            notation = gfx.read("/opt/muos/config/clock/notation", "0")
            clock_index = int(notation) if notation.isdecimal() else 0
            clock_format = (clock_formats[clock_index] if clock_index < len(clock_formats)
                            else gfx.read("/opt/muos/config/clock/custom", "%I:%M %p"))
            labels = {1: time.strftime(clock_format), 5: "sourappleOS",
                      6: f"{self.capacity or 0}%"}
            widgets = [item for value in values for item in ((3, 6) if value == 8 else (value,))]
            face = self.preview_font()
            size = 20
            widths = [screen.text_width_for(labels[v], size, face) if v in labels else (44 if v == 7 else 26)
                      for v in widgets]
            total = min(183, sum(widths) + 4 * max(0, len(widths) - 1))
            x = left + (0 if region == 0 else (183 - total) // (2 if region == 1 else 1))
            for value, width in zip(widgets, widths):
                if value in labels:
                    if x < left + 183:
                        screen.text(labels[value], x, 9, size, face=face, max_width=left + 183 - x)
                elif x + width <= left + 183:
                    self.draw_icon(value, x, 9)
                x += width + 4
        phase = time.monotonic() * 13
        style = self.choice if self.popup == OPTIONS[1] else self.style
        look = ICON_LOOKS.get(style)
        for offset in ((0,) if style == 3 else (-1, 1, 0)):
            index = self.tile + offset
            if 0 <= index < len(self.order):
                suffix = ("-bright" if style in (2, 4) else "-side") if offset else ("-compact" if style in (1, 4) else "")
                width, height = (166, 217) if offset else ((230, 302) if style in (1, 4) else (268, 352))
                x = 320 + offset * (177 if style in (1, 4) else 206) - width // 2
                angle = math.sin(phase + index * 1.7) * (2.3 if offset else 1.6)
                item = self.order[index]
                art = tile_art(item, self.pins)
                root = HOME / "looks" / look if look else HOME
                y = 240 - height // 2
                screen.image(root / f"{art}{suffix}.png", x, y, width, height,
                             angle=0 if self.preview_mode == 2 or self.popup == OPTIONS[1] else angle)
                if look in ("icon-corner", "icon-center") and art in ("pin-game", "pin-app"):
                    screen.text(tile_label(item, self.pins), x + width // 2, y + height * 73 // 100,
                                15 if offset else 19, align="center", max_width=width * 3 // 4)
        if self.preview_mode == 2:
            screen.rounded(427, 448, 195, 27, 9, (20, 24, 36))
            screen.text("Y Gallery   A Choose", 612, 454, 14, align="right")
            return
        settings = ("Theme default" if self.wall == "-" else Path(self.wall).stem.removeprefix("wall-").replace("-", " "),
                    STYLES[self.style], FONTS[self.font], FONT_SIZES[FONT_SIZE_VALUES.index(self.font_size)])
        for i, (name, value) in enumerate(zip(OPTIONS, settings)):
            x = 18 + i * 153
            screen.rounded(x, 382, 145, 53, 10, (54, 68, 100) if self.row == 2 and self.option == i else (31, 38, 55))
            screen.text(name, x + 9, 385, 17, max_width=126)
            screen.text(value, x + 9, 413, 13, (174, 185, 211), max_width=126)
        instructions = "A Move     X Remove     Y Tiles     Up / Down Sections"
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
        if self.popup == OPTIONS[0] and self.folder_picker:
            groups = self.grouped_wallpapers()
            names = tuple(groups)
            start = (self.collection // 8) * 8
            screen.rounded(15, 53, 610, 374, 14, (20, 24, 36))
            screen.text("Wallpaper libraries", 31, 67, 23)
            for index, name in enumerate(names[start:start + 8], start):
                row, col = divmod(index - start, 4)
                x, y = 31 + col * 146, 100 + row * 145
                focused = index == self.collection
                screen.rounded(x, y, 136, 136, 9, (105, 129, 173) if focused else (34, 40, 55))
                cover = next((wall for wall in groups[name] if wall != "-"), None)
                if cover:
                    screen.image(self.preview_path(cover), x + 4, y + 4, 128, 128, cover=True, opacity=175)
                screen.rounded(x + 7, y + 53, 122, 31, 7, (26, 31, 43))
                screen.text(name, x + 68, y + 59, 16, align="center", max_width=114)
                screen.text(str(len(groups[name])), x + 121, y + 115, 13, align="right")
            screen.text("A Open   X Import   B Back", 31, 390, 15)
            return
        entries = self.popup_entries()
        if self.popup == OPTIONS[0]:
            start = (self.choice // 6) * 6
            screen.rounded(15, 53, 610, 374, 14, (20, 24, 36))
            screen.text("Wallpaper", 31, 66, 23)
            screen.text(f"{self.collections()[self.collection]}", 606, 73, 16,
                        (194, 205, 228), align="right")
            choices = self.wall_choices()
            for i in range(start, min(start + 6, len(entries))):
                row, col = divmod(i - start, 3)
                x, y = 31 + col * 195, 106 + row * 139
                chosen = i == self.choice
                screen.rounded(x, y, 187, 128, 9, (86, 104, 145) if chosen else (34, 40, 55))
                wall = choices[i]
                if wall != "-":
                    screen.image(self.preview_path(wall), x + 4, y + 4, 179, 98, cover=True)
                    if wall.startswith("wall-Live-"):
                        screen.image(HOME / "live" / wall.removeprefix("wall-Live-"), x + 5, y + 36, 177, 27)
                if wall in self.wall_favourites:
                    screen.rounded(x + 8, y + 8, 45, 20, 5, (20, 24, 36))
                    screen.text("Fav", x + 15, y + 10, 12)
                if wall == self.wall:
                    screen.rounded(x + 115, y + 8, 62, 20, 5, (20, 24, 36))
                    screen.text("Applied", x + 121, y + 9, 12)
                screen.text(entries[i], x + 8, y + 105, 15, max_width=172)
            if not entries:
                screen.text("Favourite a wallpaper by pressing START in its gallery.", 31, 120, 16, max_width=576)
            screen.text(self.message or f"{min(self.choice+1,len(entries))}/{len(entries)}   A Choose   Y Preview   START Favourite   B Back", 31, 390, 15, max_width=576)
            return
        visible = min(len(entries), 10)
        start = min(max(0, self.choice - 4), len(entries) - visible)
        height = visible * 33 + 81
        top = (480 - height) // 2
        screen.rounded(136, top, 368, height, 14, (22, 31, 42))
        screen.text(self.popup, 152, top + 10, 20)
        for index in range(start, start + visible):
            entry = entries[index]
            y = top + 42 + 33 * (index - start)
            if index == self.choice:
                screen.rounded(147, y, 346, 31, 8, (50, 82, 106))
            if self.popup == "Header":
                self.draw_icon(index, 157, y + 2)
            screen.text(entry, 196 if self.popup == "Header" else 156, y + 5, 17)
        hint = f"{self.choice + 1}/{len(entries)}     " if len(entries) > visible else ""
        screen.text(hint + "A Choose     B Back", 153, top + height - 29, 15)
