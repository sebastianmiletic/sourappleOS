#!/usr/bin/env python3
import os
import json
import sys
import struct
import time
import subprocess
from pathlib import Path

import display as gfx
import home_pins
from importlib import import_module
from customize import Customize
from sharky import Sharky
from library import ASSETS, MEDIA, ROOT, Favourites, applications, clean, consoles, display_title, franchises, stem, stock_art

BG = (34, 34, 36)
CARD = (47, 47, 50)
FOCUS = (236, 236, 239)
LIGHT = (244, 244, 245)
MUTED = (179, 180, 186)
INK = (25, 27, 30)
EPIC_AMBER = (255, 174, 0)
EPIC_STYLE = ROOT / "epic-cody"
HOME_DOUBLE_PRESS = .60
set_blend_mode = gfx.api(gfx.SDL, "SDL_SetRenderDrawBlendMode", gfx.I, gfx.P, gfx.I)
KEYBOARD = ("1234567890", "QWERTYUIOP", "ASDFGHJKL-", "ZXCVBNM ./")


class Browser:
    def __init__(self, screen, mode):
        self.screen = screen
        self.consoles = [] if mode == "apps" else consoles()
        self.platform_art = {name: art for _, name, art, _, _ in self.consoles}
        self.franchises = None
        self.sort_franchises = False
        self.view_positions = [0, 0]
        self.apps = applications() if mode == "apps" else None
        self.app_pins = self.pinned_apps() if mode == "apps" else set()
        self.system = self.item = self.key_row = self.key_col = 0
        self.mode = mode
        self.query = ""
        self.favourites = Favourites()
        self.favourite_rows = []
        self.search_return = ("explore", 0)
        self.feedback = ""
        self.feedback_until = 0
        self.transition_started = 0
        self.keyboard = mode == "search"
        self.results = []
        self.search_games = None
        self.lookup = {}
        try:
            self.notes = json.loads((ROOT / "game-notes.json").read_text())
        except (OSError, ValueError):
            self.notes = {}
        self.game_rows = {}
        self.request = None
        self.art_lookup = {}
        self.note_cache = {}
        self.home_deadline = None
        self.status = False
        self.status_selection = 0
        self.music_focus = 1
        self.status_task = None
        self.status_picker = None
        self.status_vpn = None
        self.vpn_visible = False
        self.status_data = 0
        self.previous_cpu = gfx.cpu_sample()
        self.next_refresh = 0
        self.frames = 0
        for _, name, _, catalogue, games in self.consoles:
            for path in games:
                self.lookup[path] = (name, catalogue)
        self.update_favourites()
        if self.keyboard:
            self.filter()

    def update_favourites(self):
        self.favourite_rows = [(display_title(path) if path in self.lookup else title, name, path)
                               for title, name, path in self.favourites.rows(self.lookup)]
        if self.mode == "favourites":
            self.item = min(self.item, max(0, len(self.favourite_rows) - 1))

    def toggle_favourite(self, title, value):
        try:
            added = self.favourites.toggle(value, title)
            self.feedback = "Added to Favourites" if added else "Removed from Favourites"
        except (OSError, ValueError):
            self.favourites.reload()
            self.feedback = "Could not update Favourites"
        self.feedback_until = time.monotonic() + 1.8
        self.update_favourites()

    def filter(self):
        if self.apps is None:
            self.apps = applications()
        tokens = [clean(word) for word in self.query.split() if clean(word)]
        self.item = 0
        if not tokens:
            self.results = [(title, "App", value) for title, value in self.apps]
            return
        results = [(title, "App", value) for title, value in self.apps if all(t in clean(title) for t in tokens)]
        if self.search_games is None:
            self.search_games = []
            for path, (system, _) in self.lookup.items():
                title = display_title(path)
                self.search_games.append((clean(title), title, system, path))
        results.extend((title, system, path) for key, title, system, path in self.search_games
                       if all(token in key for token in tokens))
        self.results = results

    def line(self, value, x, y, width, size=17, tint=LIGHT):
        # The proportional estimate leaves room for the ellipsis in the narrower rows.
        estimate = width // (size * 3 // 5)
        self.screen.text(value if len(value) <= estimate else value[:estimate - 1] + "…", x, y, size, tint)

    def image(self, path, x, y, width, height, *, cover=False):
        if not path:
            return False
        d = self.screen
        if path not in d.art:
            image = gfx.load_image(d.renderer, os.fsencode(path))
            if not image:
                return False
            d.art[path] = image
            if len(d.art) > 14:
                gfx.destroy_texture(d.art.popitem(last=False)[1])
        d.art.move_to_end(path)
        tex = d.art[path]
        iw, ih = gfx.I(), gfx.I()
        gfx.query(tex, None, None, gfx.C.byref(iw), gfx.C.byref(ih))
        if not iw.value or not ih.value:
            return False
        if cover:
            ratio = max(width / iw.value, height / ih.value)
            w, h = round(width / ratio), round(height / ratio)
            source = gfx.Rect((iw.value - w) // 2, (ih.value - h) // 2, w, h)
            target = gfx.Rect(x, y, width, height)
            gfx.copy(d.renderer, tex, gfx.C.byref(source), gfx.C.byref(target))
        else:
            ratio = min(width / iw.value, height / ih.value)
            w, h = round(iw.value * ratio), round(ih.value * ratio)
            target = gfx.Rect(x + (width - w) // 2, y + (height - h) // 2, w, h)
            gfx.copy(d.renderer, tex, None, gfx.C.byref(target))
        return True

    def artwork(self, path):
        if path in self.art_lookup:
            return self.art_lookup[path]
        _, catalogue = self.lookup.get(path, ("", None))
        if catalogue:
            for section in ("preview", "box"):
                for suffix in ("", "-pre"):
                    for ext in sorted(ASSETS):
                        candidate = MEDIA / catalogue / section / (stem(path) + suffix + ext)
                        if candidate.is_file():
                            self.art_lookup[path] = candidate
                            return candidate
        folder = next((p for p in path.parents if p.parent.name == "ROMS"), path.parent)
        if folder not in self.art_lookup:
            self.art_lookup[folder] = stock_art(folder)
        artwork = self.art_lookup[folder]
        if path.name.casefold() == "eboot.pbp":
            return artwork.get(clean(path.parent.name)) or artwork.get(clean(stem(path)))
        return artwork.get(clean(stem(path)))

    @property
    def groups(self):
        return self.franchises if self.sort_franchises else self.consoles

    def toggle_sort(self):
        self.view_positions[self.sort_franchises] = self.system
        self.sort_franchises = not self.sort_franchises
        if self.sort_franchises and self.franchises is None:
            self.franchises = franchises(self.consoles)
        self.system = self.view_positions[self.sort_franchises]
        self.mode, self.item = "explore", 0
        self.transition_started = 0

    def draw_franchise(self, name, paths):
        d = self.screen
        sample = next((art for path in paths[:8] if (art := self.artwork(path))), None)
        if name == "Pokémon":
            sample = ROOT.parent / "home-slide/wallpapers/wall-Games-Pokemon-Camp.png"
        if not sample and paths:
            platform = self.lookup[paths[0]][0]
            sample = EPIC_STYLE / "systems" / f"{self.platform_art.get(platform, 'arcade')}.jpg"
        if name == "Star Wars":
            sample = ROOT.parent / "home-slide/wallpapers/wall-Games-Star-Wars-Battlefront-II.png"
        self.image(sample, 177, 0, 463, 480, cover=True)
        set_blend_mode(d.renderer, 1)
        self.shade(0, 0, 177, 480, 255)
        for index in range(24):
            self.shade(177 + index * 13, 0, 13, 480, round(255 * (1 - index / 24) ** 1.6))
        self.shade(0, 445, 640, 35, 185)
        set_blend_mode(d.renderer, 0)
        d.text("FRANCHISE", 12, 47, tint=LIGHT, face="body")
        d.text(name.upper(), 10, 75, tint=LIGHT, face="poster", max_width=480)
        count = f"{len(paths)} {'GAME' if len(paths) == 1 else 'GAMES'} AVAILABLE"
        d.text(count, 2, 296, tint=EPIC_AMBER, face="count")
        d.text("A OPEN   SELECT CONSOLES   Y SEARCH   B HOME", 8, 458, tint=LIGHT, face="body")

    def draw_platform(self):
        d = self.screen
        d.text("Explore", 24, 18, 20)
        if not self.groups:
            d.text("No console folders with games", 24, 215, 26)
            return
        _, name, img, _, games = self.groups[self.system]
        if self.sort_franchises:
            self.draw_franchise(name, games)
            return
        if self.image(EPIC_STYLE / "systems" / f"{img}.jpg", 0, 0, 640, 480):
            count = f"{len(games)} {'GAME' if len(games) == 1 else 'GAMES'} AVAILABLE"
            d.text(count, 2, 296, tint=EPIC_AMBER, face="count")
            d.text("A OPEN   SELECT FRANCHISES   Y SEARCH   B HOME", 8, 458,
                   tint=(143, 143, 143), face="body")
            return
        self.line(f"{self.system + 1} / {len(self.consoles)}", 526, 21, 90, 15, MUTED)
        photo = ROOT / "art" / f"{img}.png"
        if not self.image(photo, 44, 57, 552, 313):
            self.image(ROOT / "art/arcade.png", 44, 57, 552, 313)
        d.text("‹", 22, 201, 26, MUTED)
        d.text("›", 600, 201, 26, MUTED)
        self.line(name, 26, 381, 585, 32)
        d.text(f"{len(games)} titles", 27, 423, 17, MUTED)
        d.text("Select  Franchises    A  Open    Y  Search    B  Home", 24, 449, 15, MUTED)

    def shade(self, x, y, width, height, opacity):
        renderer = self.screen.renderer
        gfx.color(renderer, 0, 0, 0, opacity)
        gfx.rect(renderer, gfx.C.byref(gfx.Rect(x, y, width, height)))

    def note(self, title, path):
        if path not in self.note_cache:
            _, catalogue = self.lookup.get(path, ("", None))
            note = ""
            if catalogue:
                for suffix in ("", "-pre"):
                    candidate = MEDIA / catalogue / "text" / (stem(path) + suffix + ".txt")
                    try:
                        note = " ".join(candidate.read_text(errors="replace").split())
                    except OSError:
                        continue
                    if note:
                        break
            if not note:
                key = clean(title.split(" (", 1)[0])
                for prefix in range(10):
                    if key and key[0].isdigit():
                        key = key[1:]
                    else:
                        break
                note = self.notes.get(key, "")
            self.note_cache[path] = note
        return self.note_cache[path]

    def draw_game(self):
        d = self.screen
        rows = self.rows()
        if not rows:
            d.text("FAVOURITES", 24, 54, tint=LIGHT, face="poster_small")
            d.text("Press X on a game to add it.", 24, 161, 17, MUTED)
            d.text("Y  SEARCH     B  HOME", 15, 454, tint=LIGHT, face="body")
            return
        title, section, path = rows[self.item]
        artwork = self.artwork(path)
        if not self.image(artwork, 177, 0, 463, 480, cover=True):
            slot = self.platform_art.get(section, "arcade")
            fallback = ROOT / "art" / f"{slot}.png"
            self.image(fallback, 177, 0, 463, 480, cover=True)
        set_blend_mode(d.renderer, 1)
        self.shade(0, 0, 177, 480, 255)
        for i in range(24):
            self.shade(177 + i * 13, 0, 13, 480, round(255 * (1 - i / 24) ** 1.6))
        for i in range(10):
            self.shade(177, 420 + i * 6, 463, 6, 26 + i * 21)
        set_blend_mode(d.renderer, 0)
        d.text(section, 12, 47, tint=LIGHT, face="body")
        lines = [title.upper()]
        face = "poster"
        if d.text_width(lines[0], face) > 473:
            face = "poster_small"
            line, lines = "", []
            for word in title.upper().split():
                combined = f"{line} {word}".strip()
                if line and d.text_width(combined, face) > 473:
                    lines.append(line)
                    line = word
                else:
                    line = combined
            if line:
                lines.append(line)
        for i, line in enumerate(lines[:3]):
            d.text(line, 10, 75 + i * 50, tint=LIGHT, face=face, max_width=480)
        d.text("A  PLAY", 14, 241, tint=LIGHT, face="heading")
        label = f"{self.item + 1} / {len(rows)}"
        if self.favourites.contains(path):
            label += "  ★"
        d.text(label, 14, 296, tint=EPIC_AMBER, face="count")
        summary = self.note(title, path)
        line, rows = "", []
        for word in summary.split():
            candidate = f"{line} {word}".strip()
            if d.text_width(candidate, "body") > 208 and line:
                rows.append(line)
                line = word
            else:
                line = candidate
            if len(rows) == 5:
                break
        if line and len(rows) < 5:
            rows.append(line)
        for i, description in enumerate(rows):
            d.text(description, 14, 337 + i * 18, tint=LIGHT, face="body", max_width=218)
        toggle = "REMOVE FAVOURITE" if self.favourites.contains(path) else "FAVOURITE"
        d.text(f"‹ ›  BROWSE     X  {toggle}     Y  SEARCH     B  BACK", 13, 455, tint=LIGHT, face="body")

    def draw_list(self, rows):
        d = self.screen
        if not rows:
            d.text("No matches", 24, 105, 20, MUTED)
            return
        start = max(0, min(self.item - 3, len(rows) - 8))
        for row, (title, kind, value) in enumerate(rows[start:start + 8]):
            top = 66 + row * 44
            active = start + row == self.item
            d.box(17, top, 363, 38, FOCUS if active else CARD)
            self.line(title, 27, top + 8, 340, 17, INK if active else LIGHT)
        title, kind, value = rows[self.item]
        d.box(395, 66, 225, 343, CARD)
        preview = self.artwork(value) if kind != "App" else None
        if not self.image(preview, 404, 77, 207, 251):
            d.text("No preview", 447, 183, 17, MUTED)
        self.line(title, 406, 345, 205, 17)
        self.line(kind, 406, 377, 205, 15, MUTED)

    @staticmethod
    def pinned_apps():
        pins = home_pins.records()
        order = home_pins.order_values(home_pins.layout(), pins)
        return {title for title, index in home_pins.BUILTIN_APPS.items() if index in order} | {
            title for index, (kind, _, title) in pins.items() if kind == "app" and index in order
        }

    def draw_apps(self):
        d = self.screen
        background = (16, 18, 24)
        header = (25, 28, 37)
        focus = (51, 59, 78)
        muted = (158, 166, 183)
        text = (236, 239, 246)
        d.box(0, 0, 640, 480, background)
        d.rounded(12, 7, 616, 43, 13, header)
        d.text("Applications", 28, 14, 23, text)
        rows = self.rows()
        d.text(f"{len(rows)} installed", 610, 19, 15, muted, align="right")
        if not rows:
            d.text("No applications installed", 28, 90, 20, muted)
        visible = 8
        start = max(0, min(self.item - 3, len(rows) - visible))
        icons = ROOT.parent / "quick-icons"
        artwork = ROOT.parent / "home-slide"
        named = {"Icarus": "fishy", "OpenCloud": "opencloud", "OpenCloud Browser": "opencloud",
                 "Clamidia": "chlamydia", "SourApple Music": "music", "Photos": "photos",
                 "YouTube": "pin-youtube"}
        for row, (title, _, _) in enumerate(rows[start:start + visible]):
            index = start + row
            y = 66 + row * 45
            active = index == self.item
            if active:
                d.rounded(20, y, 594, 41, 10, focus)
            art = named.get(title)
            if art and self.image(artwork / "looks/icon-only" / (art + "-side.png"), 30, y + 6, 34, 28, cover=True):
                pass
            else:
                glyph = {"Lock Screen": "settings", "File Explorer": "slots", "Archive Manager": "download"}.get(title)
                if glyph:
                    self.image(icons / (glyph + ".png"), 34, y + 9, 24, 24)
                else:
                    for dx in (0, 10):
                        for dy in (0, 10):
                            d.rounded(35 + dx, y + 11 + dy, 7, 7, 2, muted)
            d.text(title, 76, y + 9, 19, text, max_width=424)
            if title in self.app_pins:
                d.text("Pinned", 566, y + 12, 13, muted, align="right")
            if active:
                d.draw_line(590, y + 15, 595, y + 20, text)
                d.draw_line(595, y + 20, 590, y + 25, text)
        if len(rows) > visible:
            track_height = visible * 45 - 4
            thumb = max(24, round(track_height * visible / len(rows)))
            bar_y = 66 + round((track_height - thumb) * start / (len(rows) - visible))
            d.rounded(621, 66, 3, track_height, 1, header)
            d.rounded(621, bar_y, 3, thumb, 1, muted)
        d.draw_line(20, 436, 620, 436, (47, 52, 66))
        for x, button, label in ((20, "A", "Open"), (138, "X", "Pin / Unpin"),
                                 (313, "START", "Native list"), (522, "B", "Home")):
            width = 54 if button == "START" else 22
            d.rounded(x, 445, width, 23, 7, header)
            d.text(button, x + width // 2, 448, 13, text, align="center")
            d.text(label, x + width + 7, 449, 14, muted)

    def rows(self):
        if self.mode == "apps":
            return [(title, "App", path) for title, path in self.apps]
        if self.mode == "search":
            return self.results
        if self.mode == "favourites":
            return self.favourite_rows
        key = (self.sort_franchises, self.system)
        if key not in self.game_rows:
            _, name, _, _, games = self.groups[self.system]
            self.game_rows[key] = [(display_title(path), self.lookup.get(path, (name, None))[0], path) for path in games]
        return self.game_rows[key]

    def draw_search(self):
        d = self.screen
        d.text("Search library", 22, 14, 23)
        d.box(22, 50, 596, 42, CARD)
        d.box(22, 50, 596, 42, FOCUS, frame=True)
        self.line(self.query or "Game or app name", 36, 60, 566, 19, MUTED if not self.query else LIGHT)
        if not self.keyboard:
            if self.query:
                self.draw_list(self.results)
                d.text("A  Open    X  Favourite    Start  Edit    Y  Close", 22, 451, 15, MUTED)
            else:
                d.text("Search games and apps", 24, 112, 20)
                d.text("Press Start to type", 24, 148, 15, MUTED)
                d.text("Y  Close search", 24, 445, 15, MUTED)
            return
        d.text(f"{len(self.results)} results", 22, 106, 16, MUTED)
        for r, values in enumerate(KEYBOARD):
            for c, letter in enumerate(values):
                x, y = 22 + c * 60, 145 + r * 58
                active = (r, c) == (self.key_row, self.key_col)
                d.box(x, y, 54, 51, FOCUS if active else CARD)
                key = letter if letter != " " else "Space"
                d.text(key, x + (18 if letter != " " else 7), y + 12, 20 if letter != " " else 13, INK if active else LIGHT)
        d.text("A  Type    X  Erase    Start  Results    Y  Close", 22, 446, 15, MUTED)

    def draw_status(self):
        now = time.monotonic()
        if now >= self.next_refresh:
            total, idle = gfx.cpu_sample()
            before, prev_idle = self.previous_cpu
            self.status_data = max(0, min(100, 100 - (idle - prev_idle) * 100 // max(1, total - before)))
            self.previous_cpu = total, idle
            self.next_refresh = now + 1
            if self.status_task is None or self.status_task.poll() is not None:
                self.status_task = subprocess.Popen(["/bin/sh", str(ROOT / "quick-status.sh")])
        import_module("game-panel").draw_panel(self.screen, 2 if self.vpn_visible else 0, self.status_selection,
                                              self.status_data, "Explore", music_focus=self.music_focus,
                                              picker=self.status_picker, vpn=self.status_vpn)

    def draw(self):
        d = self.screen
        d.box(0, 0, 640, 480, BG)
        if self.mode == "apps":
            self.draw_apps()
        elif self.mode == "explore":
            self.draw_platform()
        elif self.mode == "search":
            self.draw_search()
        else:
            self.draw_game()
        if time.monotonic() < self.feedback_until:
            d.box(203, 405, 421, 36, (27, 27, 29))
            d.text(self.feedback, 215, 412, 15, EPIC_AMBER)
        elapsed = time.monotonic() - self.transition_started
        if elapsed < .15:
            set_blend_mode(d.renderer, 1)
            self.shade(0, 0, 640, 480, round(114 * (1 - elapsed / .15) ** 2))
            set_blend_mode(d.renderer, 0)
        if self.status:
            self.draw_status()
        gfx.present(d.renderer)
        self.frames += 1

    def home_pending(self):
        return self.home_deadline is not None and time.monotonic() >= self.home_deadline

    def handle(self, key):
        if key == "home":
            if self.home_deadline is not None:
                self.status = not self.status
                self.status_picker = None
                self.status_vpn = import_module("game-panel").VpnTab() if self.status else None
                self.vpn_visible = False
                self.transition_started = 0
                self.next_refresh = 0
                self.home_deadline = None
            else:
                self.home_deadline = time.monotonic() + HOME_DOUBLE_PRESS
            return True
        self.home_deadline = None
        if self.status:
            panel = import_module("game-panel")
            if self.status_picker and self.status_picker.kind:
                self.status_picker.handle(key)
            elif key == "back":
                self.status = False
                self.status_vpn = None
                self.vpn_visible = False
            elif key in ("prev_tab", "next_tab"):
                self.vpn_visible = not self.vpn_visible
                if self.vpn_visible:
                    self.status_vpn.run("status")
            elif self.vpn_visible:
                self.status_vpn.handle(key)
            elif key in ("up", "down"):
                self.status_selection = (self.status_selection + (-1 if key == "up" else 1)) % len(panel.CONTROLS)
            elif key == "select" and (self.status_selection == 0 or self.status_selection >= 4):
                self.status_picker = panel.ConnectivityPicker()
                self.status_picker.open(self.status_selection)
            elif key in ("left", "right", "select"):
                self.music_focus, command = import_module("game-panel").quick_input(
                    self.status_selection, self.music_focus, key)
                if command and (self.status_task is None or self.status_task.poll() is not None):
                    self.status_task = subprocess.Popen(["/bin/sh", str(ROOT / "wave-controls.sh"), command])
                    self.next_refresh = 0
            return True
        if key == "native" and self.mode in ("explore", "games"):
            self.toggle_sort()
            return True
        if key == "erase":
            if self.mode == "search":
                self.mode, self.item = self.search_return
                self.keyboard = False
            else:
                self.search_return = (self.mode, self.item)
                self.mode = "search"
                self.keyboard = True
                self.filter()
            return True
        if self.mode == "explore":
            if key == "back":
                return False
            if self.groups:
                if key in ("left", "right"):
                    self.system = (self.system + (1 if key == "right" else -1)) % len(self.groups)
                    self.transition_started = time.monotonic()
                elif key == "select":
                    self.mode, self.item = "games", 0
            return True
        if self.keyboard:
            if key in ("back", "start"):
                self.keyboard = False
            elif key == "select":
                self.query = (self.query + KEYBOARD[self.key_row][self.key_col])[:40]
                self.filter()
            elif key == "edit":
                self.query = self.query[:-1]
                self.filter()
            elif key in ("left", "right"):
                self.key_col = (self.key_col + (1 if key == "right" else -1)) % 10
            elif key in ("up", "down"):
                self.key_row = (self.key_row + (1 if key == "down" else -1)) % 4
            return True
        if key == "back":
            if self.mode == "search":
                self.mode, self.item = self.search_return
                return True
            if self.mode == "games":
                self.mode = "explore"
                return True
            return False
        if key == "start" and self.mode == "search":
            self.keyboard = True
            return True
        if key == "start" and self.mode == "apps":
            self.request = ("Applications", "App", "appmenu")
            return False
        rows = self.rows()
        if rows and ((self.mode == "apps" and key == "edit") or (self.mode == "favourites" and key == "start")):
            title, kind, value = rows[self.item]
            try:
                added = home_pins.toggle("app" if kind == "App" else "game", value, title)
                self.feedback = "Pinned to Home" if added else "Removed from Home"
                if self.mode == "apps":
                    self.app_pins = self.pinned_apps()
            except (OSError, ValueError) as error:
                self.feedback = str(error)
            self.feedback_until = time.monotonic() + 2
            return True
        if self.mode == "search" and not self.query:
            return True
        if rows and key in ("up", "down", "left", "right"):
            if self.mode != "search":
                delta = -1 if key in ("left", "up") else 1
                self.item = (self.item + delta) % len(rows)
                self.transition_started = time.monotonic()
            else:
                delta = {"up": -1, "down": 1, "left": -8, "right": 8}[key]
                self.item = max(0, min(len(rows) - 1, self.item + delta))
        if rows and key == "edit":
            title, kind, value = rows[self.item]
            if kind != "App":
                self.toggle_favourite(title, value)
                return True
            if self.mode == "search":
                self.keyboard = True
                return True
        if self.mode in ("games", "favourites") and rows:
            if (self.mode, key) in (("games", "start"), ("favourites", "native")):
                title, _, value = rows[self.item]
                self.request = (title, "Native view", value)
                return False
        if rows and key == "select":
            self.request = rows[self.item]
            return False
        return True


def launch(result):
    action = Path("/run/muos/action")
    if result is None:
        action.write_text("launcher\n")
        return
    _, kind, value = result
    if kind == "App":
        if isinstance(value, Path):
            Path("/run/muos/application").write_text(f"{value}\n")
            value = "app"
        action.write_text(f"{value}\n")
        return
    if value.parent.name in ("GC", "WII") and value.suffix.lower() == ".iso":
        if Path("/mnt/mmc/MUOS/emulator/dolphin/dolphin_libretro.so").is_file():
            Path("/run/muos/sourapple-dolphin").write_text(str(value) + "\n")
            action.write_text("sourapple-dolphin\n")
            return
    if kind != "Native view" and subprocess.run(["/opt/muos/frontend/muswitch", str(value)]).returncode == 0:
        action.write_text("launcher\n")
        return
    Path("/tmp/explore_dir").write_text(f"{value.parent}\n")
    Path("/tmp/explore_name").write_text(f"{value.name}\n")
    action.write_text("explore\n")


class HomeInput:
    event = struct.Struct("@llHHi")

    def __init__(self):
        self.fd = None
        self.down = self.combo = False
        for node in Path("/sys/class/input").glob("event*"):
            if gfx.read(node / "device/name") != "muOS-Keys":
                continue
            try:
                self.fd = os.open(Path("/dev/input") / node.name, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass
            break

    def check(self, app):
        if self.fd is None:
            return
        try:
            data = os.read(self.fd, self.event.size * 32)
        except BlockingIOError:
            return
        for _, _, kind, code, value in self.event.iter_unpack(data):
            if kind != 1:
                continue
            if code == 316:
                if value == 1:
                    self.down, self.combo = True, False
                elif value == 0 and self.down:
                    self.down = False
                    if not self.combo:
                        app.handle("home")
            elif self.down and value == 1:
                self.combo = True

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "explore"
    if mode == "clamidia":
        from clamidia_ui import run_handheld
        run_handheld(HomeInput())
        launch(None)
        return
    screen = gfx.Display()
    customization = mode in ("customize", "sharky", "music", "photos", "youtube", "offline", "files", "lock-setup", "updates")
    if mode == "music":
        from music_ui import Music
        app = Music(screen)
    elif mode == "photos":
        from photos import Photos
        app = Photos(screen)
    elif mode == "youtube":
        from youtube_ui import YouTube
        app = YouTube(screen, Path(sys.argv[2]), Path(sys.argv[3]))
    elif mode == "offline":
        from offline_tools import OfflineTools
        app = OfflineTools(screen)
    elif mode == "files":
        from files_ui import Files
        app = Files(screen)
    elif mode == "updates":
        from updates_ui import Updates
        app = Updates(screen)
    elif mode == "lock-setup":
        from lockscreen import LockSetup
        app = LockSetup(screen)
    else:
        app = Sharky(screen) if mode == "sharky" else Customize(screen) if customization else Browser(screen, mode)
    controls = {0: "select", 1: "back", 2: "edit", 3: "erase", 4: "native", 5: "home", 6: "start",
                9: "prev_tab", 10: "next_tab", 11: "up", 12: "down", 13: "left", 14: "right"}
    keys = {1073741906:"up", 1073741905:"down", 1073741904:"left", 1073741903:"right",
            13:"select", 27:"back", 120:"edit", 121:"erase", 109:"home", 115:"start"}
    opened = [gfx.controller_open(i) for i in range(gfx.controllers()) if gfx.is_controller(i)]
    home_input = HomeInput()
    event = (gfx.B * 64)()
    running = True
    def stop_icarus(_signal, _frame):
        nonlocal running
        running = False

    if mode in ("sharky", "youtube"):
        import signal
        signal.signal(signal.SIGTERM, stop_icarus)
    delay = time.monotonic()
    dirty = True
    next_frame = 0
    held = {}
    repeatable = {"up", "down", "left", "right", "back", "prev_tab", "next_tab"}
    repeat_delay = .34
    repeat_interval = .095
    try:
        while running:
            if Path("/run/muos/safe_quit").exists() or os.getppid() == 1:
                return
            if not customization:
                if app.home_pending():
                    break
                previous_status = app.status
                home_input.check(app)
                dirty = dirty or app.status != previous_status
            while gfx.poll(gfx.C.byref(event)):
                code = gfx.U.from_buffer(event).value
                if code == 0x100:
                    running = False
                elif code == 0x200:
                    if event[12] == 13:
                        held.clear()
                    dirty = True
                elif code == 0x653:
                    handle = gfx.controller_open(gfx.I.from_buffer(event, 8).value)
                    if handle:
                        opened.append(handle)
                else:
                    if code == 0x654:
                        held.clear()
                    if code not in (0x651, 0x652, 0x300, 0x301):
                        continue
                    controller = code in (0x651, 0x652)
                    button = event[12] if controller else gfx.I.from_buffer(event, 20).value
                    source = (controller, gfx.I.from_buffer(event, 8).value, button)
                    if code in (0x652, 0x301):
                        held.pop(source, None)
                        continue
                    if not controller and event[13]:
                        continue
                    key = (controls if controller else keys).get(button)
                    if key == "home" and code == 0x651 and (home_input.fd is not None or os.environ.get("SOURAPPLE_PANEL_OWNER")):
                        continue
                    if (key in ("prev_tab", "next_tab") and mode not in ("music", "customize", "sharky", "files")
                            and (customization or not app.status)):
                        continue
                    if key:
                        if key in repeatable and mode != "lock-setup":
                            held[source] = (key, time.monotonic() + repeat_delay)
                        running = app.handle(key)
                        dirty = True
                        if not running:
                            break
            now = time.monotonic()
            for source, (key, when) in tuple(held.items()):
                if not running:
                    break
                if now >= when:
                    running = app.handle(key)
                    held[source] = (key, now + repeat_interval)
                    dirty = True
            if dirty or (customization and app.animating() and time.monotonic() >= next_frame) or (not customization and (
                (app.status and time.monotonic() >= app.next_refresh) or (app.feedback and time.monotonic() >= app.feedback_until)
                or (app.transition_started and time.monotonic() - app.transition_started <= .2)
            )):
                app.draw()
                if customization:
                    gfx.present(screen.renderer)
                    next_frame = time.monotonic() + getattr(app, "frame_interval", .055)
                elif app.feedback and time.monotonic() >= app.feedback_until:
                    app.feedback = ""
                dirty = False
            interval = app.frame_interval if mode == "sharky" and app.animating() else .025
            time.sleep(max(0, delay + interval - time.monotonic()))
            delay = time.monotonic()
    finally:
        if mode in ("sharky", "youtube", "customize"):
            app.close()
        if home_input.fd is not None:
            os.close(home_input.fd)
        for handle in opened:
            if handle:
                gfx.controller_close(handle)
        screen.close()
    launch(None if customization else app.request)


if __name__ == "__main__":
    main()
