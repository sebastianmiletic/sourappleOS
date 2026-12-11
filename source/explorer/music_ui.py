"""Controller-first interface for local and downloadable music."""
from pathlib import Path
import queue
import threading
import time

import music_store as store

BG = (18, 20, 28)
SURFACE = (27, 30, 42)
FOCUS = (46, 48, 68)
LINE = (53, 57, 72)
ACCENT = (193, 187, 245)
TEXT = (241, 239, 248)
MUTED = (174, 179, 198)
INK = (26, 24, 38)
ICONS = Path(__file__).resolve().parent.parent / "quick-icons"
KEYS = ("1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm .'")
TABS = ("Home", "Download", "Library")


class Music:
    def __init__(self, screen):
        self.screen = screen
        self.tab = self.index = self.row = self.column = 0
        self.query = self.text = self.message = ""
        self.keyboard = None
        self.results = []
        self.playlist = None
        self.pending_track = None
        self.pick_playlist = False
        self.events = queue.SimpleQueue()
        self.job = None
        self.bytes = (0, 0)
        self.refresh = 0
        self.queue_files = []
        self.set_tab(0)

    def set_tab(self, tab):
        self.tab, self.index, self.playlist = tab % 3, 0, None
        self.pick_playlist = False
        self.pending_track = None
        self.queue_files = store.audio_files() if self.tab != 1 else []

    def animating(self):
        return time.monotonic() >= self.refresh or not self.events.empty()

    def start_job(self, operation, argument):
        if self.job and self.job.is_alive():
            self.message = "Finish the current request first"
            return
        self.bytes = (0, 0)
        self.message = "Searching…" if operation == "search" else "Downloading…"

        def run():
            try:
                result = (store.search(argument) if operation == "search"
                          else store.download(argument, lambda size, length: self.events.put(("progress", (size, length)))))
                self.events.put((operation, result))
            except (OSError, ValueError, RuntimeError) as error:
                self.events.put(("error", str(error)))
            except Exception:
                self.events.put(("error", "The source returned an invalid response"))

        self.job = threading.Thread(target=run, daemon=True)
        self.job.start()

    def rows(self):
        if self.pick_playlist:
            return [("New playlist", "Create a playlist for the selected song", "new"),
                    *((name, f"{len(tracks)} tracks", name) for name, tracks in store.playlists().items())]
        if self.tab == 0:
            return [("Find music", "Search and save tracks", "search"),
                    ("Play or pause", "Play through the SD-card library", "music"),
                    ("Browse library", "Open your songs and playlists", "library")]
        if self.tab == 1:
            return [("Search music", self.query or "Enter a title or artist", "search"),
                    *((t["title"], f"{t.get('creator') or 'Unknown artist'} · {t['license'].upper()}", t)
                      for t in self.results)]
        lists = store.playlists()
        tracks = self.queue_files
        if self.playlist:
            tracks = [store.ROOT / path for path in lists.get(self.playlist, []) if (store.ROOT / path).is_file()]
        prefix = ([] if self.playlist else [("New playlist", "Create an offline playlist", "new"),
                   *((name, f"{len(paths)} tracks", ("playlist", name)) for name, paths in lists.items())])
        return prefix + [(path.stem.split(" [")[0], path.suffix[1:].upper(), path) for path in tracks]

    def input_text(self, purpose, value=""):
        self.keyboard, self.text, self.row, self.column = purpose, value, 0, 0

    def handle(self, key):
        try:
            return self.handle_button(key)
        except (OSError, ValueError) as error:
            self.message = str(error)
            return True

    def handle_button(self, key):
        if self.keyboard:
            if key == "back":
                self.keyboard = None
            elif key == "start":
                purpose, self.keyboard = self.keyboard, None
                if purpose == "search" and self.text.strip():
                    self.query = self.text.strip()
                    self.set_tab(1)
                    self.start_job("search", self.query)
                elif purpose == "playlist" and self.text.strip():
                    store.save_playlist(self.text, self.pending_track)
                    self.pending_track = None
                    self.pick_playlist = False
                    self.index = 0
                    self.message = f"Saved {self.text.strip()}"
            elif key == "edit":
                self.text = self.text[:-1]
            elif key == "erase":
                self.text += " "
            elif key in ("up", "down"):
                self.row = (self.row + (1 if key == "down" else -1)) % len(KEYS)
            elif key in ("left", "right"):
                self.column = (self.column + (1 if key == "right" else -1)) % 10
            elif key == "select" and len(self.text) < 70:
                self.text += KEYS[self.row][self.column]
            return True
        if key in ("left", "right", "prev_tab", "next_tab"):
            self.set_tab(self.tab + (1 if key in ("right", "next_tab") else -1))
            return True
        if key == "back":
            if self.pick_playlist:
                self.pending_track = None
                self.pick_playlist = False
                self.index = 0
            elif self.playlist:
                self.playlist, self.index = None, 0
            else:
                return False
            return True
        rows = self.rows()
        if not rows:
            return True
        self.index %= len(rows)
        if key in ("up", "down"):
            self.index = (self.index + (1 if key == "down" else -1)) % len(rows)
        value = rows[self.index][2]
        if key == "edit" and isinstance(value, Path):
            self.pending_track = value
            self.pick_playlist = True
            self.index = 0
        if key == "select":
            if self.pick_playlist and value != "new":
                store.save_playlist(value, self.pending_track)
                self.pending_track = None
                self.pick_playlist = False
                self.index = 0
                self.message = f"Added to {value}"
            elif value == "new":
                self.input_text("playlist")
            elif isinstance(value, dict):
                self.start_job("download", value)
            elif isinstance(value, tuple):
                self.playlist, self.index = value[1], 0
            elif isinstance(value, Path):
                store.player("play", value, [row[2] for row in rows if isinstance(row[2], Path)])
            elif value == "search":
                self.input_text("search", self.query)
            elif value == "music":
                store.player("music")
            elif value == "library":
                self.set_tab(2)
        if key == "start":
            store.player("music")
        return True

    def draw(self):
        while not self.events.empty():
            kind, data = self.events.get()
            if kind == "progress":
                self.bytes = data
            elif kind == "search":
                self.results = data
                if self.tab == 1 and not self.keyboard:
                    self.index = 1 if data else 0
                self.message = "" if data else "No matching tracks"
            elif kind == "download":
                self.bytes = (0, 0)
                self.message = f"Saved {data.stem.split(' [')[0]}"
            else:
                self.bytes = (0, 0)
                self.message = data
        self.refresh = time.monotonic() + .75
        d = self.screen
        d.box(0, 0, 640, 480, BG)
        d.image(ICONS / "music.png", 24, 19, 27, 27)
        d.text("SourApple Music", 62, 17, 24, TEXT)
        d.box(0, 99, 640, 1, LINE)
        for index, tab in enumerate(TABS):
            x = 23 + index * 115
            active = index == self.tab
            if active:
                d.box(x, 60, 106, 34, FOCUS)
                d.box(x, 97, 106, 2, ACCENT)
            d.text(tab, x + 53, 65, 18, TEXT if active else MUTED, align="center")
        d.text("L1 / R1", 614, 70, 14, MUTED, align="right")
        if self.keyboard:
            self.draw_keyboard()
            return

        active = store.current()
        if self.tab == 0:
            self.draw_home(active)
        else:
            rows = self.rows()
            self.index = min(self.index, max(0, len(rows) - 1))
            start = max(0, min(self.index - 2, len(rows) - 5))
            if self.pick_playlist or self.playlist:
                label = "Add to playlist" if self.pick_playlist else self.playlist
            elif self.tab == 1:
                label = f"{len(self.results)} tracks found" if self.query else "Find a song"
            else:
                label = "On this device"
            d.text(label, 24, 113, 17, MUTED, max_width=510)
            if len(rows) > 5:
                d.text(f"{self.index + 1} / {len(rows)}", 615, 115, 14, MUTED, align="right")
            for index, (title, detail, value) in enumerate(rows[start:start + 5], start):
                y = 140 + (index - start) * 43
                focused = index == self.index
                if focused:
                    d.box(23, y, 594, 40, FOCUS)
                    d.box(23, y, 594, 40, ACCENT, frame=True)
                else:
                    d.box(29, y + 41, 582, 1, LINE)
                d.text(title, 35, y + 2, 17, TEXT, max_width=479)
                d.text(detail, 35, y + 21, 14, MUTED, max_width=479)
                action = "Save" if isinstance(value, dict) else "Play" if isinstance(value, Path) else "Open"
                if focused:
                    d.text(action, 603, y + 10, 15, ACCENT, align="right")
            if self.tab == 1 and not self.results and not self.query:
                d.text("Search by song title or artist.", 26, 205, 17, MUTED)
            elif not rows:
                d.text("No songs in this playlist yet.", 26, 159, 18, MUTED)
                d.text("Press X on any saved song to add it.", 26, 187, 15, MUTED)

        size, total = self.bytes
        d.box(0, 371, 640, 75, SURFACE)
        d.box(0, 371, 640, 1, LINE)
        if total > 0:
            d.box(0, 371, min(640, int(640 * size / total)), 2, ACCENT)
        d.box(23, 384, 40, 40, FOCUS)
        d.image(ICONS / "music.png", 31, 391, 24, 24)
        title = Path(active["filename"]).stem.split(" [")[0] if active else "Nothing playing"
        d.text(title, 76, 380, 18, TEXT, max_width=460)
        detail = self.message or ("Paused" if active.get("paused") else "Playing offline" if active else "Saved songs play offline")
        d.text(detail, 76, 406, 14, MUTED, max_width=460)
        d.image(ICONS / ("pause.png" if active and not active.get("paused") else "play.png"), 575, 390, 27, 27)
        hint = "A Select     Start Play / Pause     B Back"
        if self.tab == 2 and not self.pick_playlist:
            hint = "A Play / Open     X Add to playlist     Start Play / Pause     B Back"
        d.text(hint, 24, 453, 14, MUTED)

    def draw_home(self, active):
        d = self.screen
        d.text("Your music", 23, 122, 34, TEXT)
        count = len(self.queue_files)
        lists = len(store.playlists())
        status = f"{count} {'song' if count == 1 else 'songs'}  ·  {lists} {'playlist' if lists == 1 else 'playlists'}"
        d.text(status, 26, 169, 17, MUTED)
        if not count:
            d.text("Find a track and save it for offline listening.", 26, 192, 15, MUTED)
        for index, (title, _, _) in enumerate(self.rows()):
            y = 233 + index * 42
            focused = index == self.index
            if index == 1 and active:
                title = "Resume music" if active.get("paused") else "Pause music"
            if focused:
                d.box(23, y, 594, 37, FOCUS)
                d.box(23, y, 594, 37, ACCENT, frame=True)
            else:
                d.box(29, y + 39, 582, 1, LINE)
            d.text(title, 36, y + 6, 18, TEXT)
            if focused:
                d.text("A", 602, y + 7, 16, ACCENT, align="right")

    def draw_keyboard(self):
        d = self.screen
        d.text("Name playlist" if self.keyboard == "playlist" else "Search by title or artist", 24, 115, 17, MUTED)
        d.box(23, 143, 594, 46, SURFACE)
        d.box(23, 143, 594, 46, ACCENT, frame=True)
        d.text((self.text[-48:] + "▏") if self.text else "Type here", 36, 154, 20,
               TEXT if self.text else MUTED, max_width=567)
        for row, line in enumerate(KEYS):
            for col, letter in enumerate(line):
                x, y = 23 + col * 60, 204 + row * 52
                selected = (row, col) == (self.row, self.column)
                d.box(x, y, 54, 45, ACCENT if selected else SURFACE)
                d.text("Space" if letter == " " else letter.upper(), x + 27, y + 9, 14 if letter == " " else 21,
                       INK if selected else TEXT, align="center")
        submit = "Search" if self.keyboard == "search" else "Save"
        d.box(0, 439, 640, 1, LINE)
        d.text(f"A Type     X Delete     Y Space     Start {submit}     B Cancel", 24, 451, 15, MUTED)
