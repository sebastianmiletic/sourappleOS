"""Offline utilities with a shared controller layout."""

import ast
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import math
import operator
from pathlib import Path
import sqlite3
from textwrap import wrap
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from controller_text import ControllerText

TOOLS = ("World map", "Dictionary", "Calculator", "Periodic table", "Stopwatch", "Timer", "World clock", "Offline pages")
DATA = Path(__file__).resolve().parent / "offline-data"
PAGES = Path("/mnt/mmc/MUOS/offline-pages")
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Mod: operator.mod}
CALC_KEYS = "0123456789+-*/().%"
CLOCKS = (("Sydney", "Australia/Sydney"), ("Tokyo", "Asia/Tokyo"), ("London", "Europe/London"),
          ("New York", "America/New_York"), ("UTC", "UTC"))


def calculate(expression):
    def visit(node, depth=0):
        if depth > 12:
            raise ValueError("Expression is too long")
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = node.value
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand, depth + 1) * (-1 if isinstance(node.op, ast.USub) else 1)
        elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            value = OPERATORS[type(node.op)](visit(node.left, depth + 1), visit(node.right, depth + 1))
        else:
            raise ValueError("Unsupported calculation")
        if not math.isfinite(value) or abs(value) > 1e16:
            raise ValueError("Result out of range")
        return value

    if len(expression) > 80:
        raise ValueError("Expression is too long")
    return visit(ast.parse(expression, mode="eval").body)


class OfflinePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paragraphs = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self.hidden:
            self.paragraphs.append(text)


def read_page(path):
    try:
        with path.open(encoding="utf-8", errors="replace") as source:
            text = source.read(192 * 1024)
        if path.suffix.lower() == ".txt":
            return tuple(text.splitlines())
        parser = OfflinePage()
        parser.feed(text)
        return tuple(parser.paragraphs)
    except (OSError, ValueError):
        return ("This offline page could not be read.",)


class OfflineTools:
    frame_interval = .15

    def __init__(self, screen):
        self.screen = screen
        self.tool = None
        self.choice = self.cursor = self.scroll = 0
        self.keyboard = None
        self.data = ()
        self.details = ()
        self.message = ""
        self.expression = ""
        self.key = 0
        self.zoom = 0
        self.map_x = self.map_y = 0
        self.elapsed = [0., 0.]
        self.running = [None, None]
        self.duration = 300

    def animating(self):
        return self.tool in (4, 5, 6)

    def lookup(self, word):
        self.data = ()
        self.message = ""
        try:
            db = sqlite3.connect((DATA / "dictionary.sqlite3").as_uri() + "?mode=ro", uri=True)
            try:
                definitions = db.execute(
                    "SELECT DISTINCT senses.part, senses.definition FROM words JOIN senses ON senses.id=words.sense "
                    "WHERE word=? LIMIT 20", (word.casefold(),)).fetchall()
                self.data = tuple(line for part, text in definitions for line in wrap(f"{part}: {text}", 59))
                self.message = word if self.data else f"No definition for {word}"
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            self.message = "Dictionary data is unavailable"
        self.scroll = 0

    def open(self):
        self.tool = self.choice
        self.cursor = self.scroll = 0
        self.details = self.data = ()
        self.message = ""
        if self.tool == 1:
            self.keyboard = ControllerText()
        elif self.tool == 3:
            try:
                self.data = json.loads((DATA / "elements.json").read_text())
            except (OSError, ValueError):
                self.message = "Element data is unavailable"
        elif self.tool == 7:
            built_in = (("SourAppleOS controls", (
                "Use Left and Right to move between Home tiles.",
                "Press A to open the centered tile.",
                "Double-press Menu to open Quick controls.",
                "Open the paintbrush on Home to change wallpapers and status icons.",
            )), ("Dataset credits", tuple((DATA / "Sources.txt").read_text().splitlines()) if
                    (DATA / "Sources.txt").exists() else ("Reference data is unavailable.",)))
            files = sorted(path for path in PAGES.glob("*") if path.is_file() and
                           path.suffix.lower() in (".txt", ".html", ".htm"))[:64]
            self.data = built_in + tuple((path.stem.replace("-", " "), path) for path in files)

    def handle(self, key):
        step = 1 if key in ("down", "right", "next_tab") else -1
        if self.keyboard:
            if key == "back":
                self.keyboard = None
            elif key == "start":
                word, self.keyboard = self.keyboard.value.strip(), None
                if word:
                    self.lookup(word)
            else:
                self.keyboard.handle(key)
            return True
        if key == "back":
            if self.details:
                self.details = ()
                self.scroll = 0
            elif self.tool is not None:
                self.tool = None
            else:
                return False
        elif self.tool is None:
            if key in ("up", "down"):
                self.choice = (self.choice + step) % len(TOOLS)
            elif key == "select":
                self.open()
        elif self.tool == 0:
            if key in ("select", "next_tab"):
                self.zoom = min(3, self.zoom + 1)
            elif key in ("edit", "prev_tab"):
                self.zoom = max(0, self.zoom - 1)
            elif key in ("left", "right"):
                self.map_x += step * 40
            elif key in ("up", "down"):
                self.map_y += step * 34
        elif self.tool == 1:
            if key == "erase":
                self.keyboard = ControllerText()
            elif key in ("up", "down"):
                self.scroll = max(0, min(len(self.data) - 8, self.scroll + step))
        elif self.tool == 2:
            if key in ("left", "right", "up", "down"):
                delta = step * (6 if key in ("up", "down") else 1)
                self.key = (self.key + delta) % len(CALC_KEYS)
            elif key == "select" and len(self.expression) < 80:
                self.expression += CALC_KEYS[self.key]
            elif key == "edit":
                self.expression = self.expression[:-1]
            elif key == "erase":
                self.expression = self.message = ""
            elif key == "start":
                try:
                    self.message = f"{calculate(self.expression):.10g}"
                except (ArithmeticError, SyntaxError, ValueError):
                    self.message = "Invalid calculation"
        elif self.tool in (3, 7):
            if key in ("up", "down"):
                if self.details:
                    self.scroll = max(0, min(len(self.details) - 8, self.scroll + step))
                else:
                    self.cursor = max(0, min(len(self.data) - 1, self.cursor + step))
            elif key == "select" and self.data and not self.details:
                selected = self.data[self.cursor]
                if self.tool == 3:
                    fields = ("AtomicNumber", "Symbol", "Name", "AtomicWeight", "GroupBlock",
                              "StandardState", "ElectronConfiguration", "Electronegativity", "YearDiscovered")
                    self.details = tuple(f"{field}: {selected[field]}" for field in fields if selected.get(field))
                else:
                    content = read_page(selected[1]) if isinstance(selected[1], Path) else selected[1]
                    self.details = tuple(part for line in content for part in wrap(line, 59))
                self.scroll = 0
        elif self.tool in (4, 5):
            index = self.tool - 4
            if key == "select":
                if self.running[index] is None:
                    self.running[index] = time.monotonic()
                else:
                    self.elapsed[index] += time.monotonic() - self.running[index]
                    self.running[index] = None
            elif key == "edit":
                self.running[index], self.elapsed[index] = None, 0
            elif self.tool == 5 and key in ("left", "right") and self.running[index] is None:
                self.duration = min(3600, max(5, self.duration + step * 5))
        return True

    def list_rows(self, rows, selected=None):
        for i, value in enumerate(rows):
            y = 92 + i * 39
            self.screen.rounded(22, y, 596, 34, 7, (58, 72, 103) if selected == i else (26, 33, 49))
            self.screen.text(value, 35, y + 6, 16, max_width=570)

    def draw(self):
        d = self.screen
        d.box(0, 0, 640, 480, (14, 18, 28))
        d.text("Offline Tools" if self.tool is None else TOOLS[self.tool], 22, 20, 24)
        d.draw_line(22, 61, 618, 61, (43, 52, 69))
        hint = "Up / Down Move    A Open    B Exit"
        if self.tool is None:
            self.list_rows(TOOLS, self.choice)
        elif self.details:
            self.list_rows(self.details[self.scroll:self.scroll + 8])
            hint = "Up / Down Scroll    B Back"
        elif self.tool == 0:
            atlas = DATA / "atlas.png"
            if atlas.is_file():
                width = 612 * (self.zoom + 2) // 2
                height = width // 2
                self.map_x = min((width - 612) // 2, max((612 - width) // 2, self.map_x))
                self.map_y = min(max(0, (height - 326) // 2), max(min(0, (326 - height) // 2), self.map_y))
                d.image(atlas, 320 - width // 2 + self.map_x, 250 - height // 2 + self.map_y, width, height)
                d.box(0, 0, 640, 65, (14, 18, 28))
                d.text("World map", 22, 20, 24)
                d.box(0, 426, 640, 54, (14, 18, 28))
                d.text("Natural Earth country boundaries", 22, 428, 13)
            else:
                d.text("Offline atlas is unavailable", 22, 105, 17)
            hint = "D-pad Pan    A / X Zoom    B Back"
        elif self.tool == 1:
            d.text(self.message, 24, 71, 16, max_width=595)
            self.list_rows(self.data[self.scroll:self.scroll + 8])
            hint = "Y Look up a word    Up / Down Scroll    B Back"
        elif self.tool == 2:
            d.text(self.expression or "0", 25, 80, 25, max_width=590)
            d.text(self.message, 25, 120, 22)
            for i, value in enumerate(CALC_KEYS):
                x, y = 25 + i % 6 * 99, 169 + i // 6 * 70
                d.rounded(x, y, 91, 59, 8, (59, 75, 112) if i == self.key else (26, 33, 49))
                d.text(value, x + 45, y + 15, 22, align="center")
            hint = "A Type    X Delete    Y Clear    Start Calculate    B Back"
        elif self.tool in (3, 7):
            start = max(0, min(self.cursor - 3, len(self.data) - 8))
            visible = self.data[start:start + 8]
            rows = (tuple(f"{row['AtomicNumber']:>3}   {row['Symbol']:<3}   {row['Name']}" for row in visible)
                    if self.tool == 3 else tuple(row[0] for row in visible))
            self.list_rows(rows, self.cursor - start)
            if self.message:
                d.text(self.message, 24, 78, 16)
            hint = "Up / Down Move    A Details    B Back"
        elif self.tool in (4, 5):
            index = self.tool - 4
            passed = self.elapsed[index]
            if self.running[index] is not None:
                passed += time.monotonic() - self.running[index]
            value = passed if self.tool == 4 else max(0, self.duration - passed)
            if self.tool == 5 and value == 0:
                self.running[index], self.elapsed[index] = None, self.duration
                d.text("Time is up", 320, 273, 20, align="center")
            seconds = int(value)
            d.text(f"{seconds // 60:02d}:{seconds % 60:02d}", 320, 177, 68, align="center")
            hint = ("A Start / Pause    X Reset    B Back" if self.tool == 4
                    else "Left / Right Set    A Start / Pause    X Reset    B Back")
        else:
            dates = []
            for label, zone in CLOCKS:
                try:
                    zone_file = DATA / (zone.replace("/", "-") + ".tzif")
                    if zone_file.is_file():
                        with zone_file.open("rb") as stream:
                            local_zone = ZoneInfo.from_file(stream, key=zone)
                    else:
                        local_zone = timezone.utc if zone == "UTC" else ZoneInfo(zone)
                    clock = datetime.now(local_zone)
                    dates.append(f"{label}   {clock:%H:%M}   {clock:%a %d %b}")
                except ZoneInfoNotFoundError:
                    dates.append(f"{label}   Time-zone data unavailable")
            self.list_rows(dates)
            hint = "B Back"
        d.draw_line(22, 449, 618, 449, (43, 52, 69))
        d.text(hint, 22, 457, 14)
        if self.keyboard:
            self.keyboard.draw(d, "Look up a word")
