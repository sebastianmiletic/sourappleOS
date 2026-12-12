"""Controller-first interface for local and downloadable music."""
from pathlib import Path
import re
from importlib import import_module
import queue
import threading
import time

import music_store as store

BG = (0, 0, 0)
SURFACE = (15, 15, 16)
FOCUS = (33, 34, 35)
LINE = (49, 50, 51)
ACCENT = (179, 240, 181)
TEXT = (249, 249, 248)
MUTED = (180, 183, 179)
INK = (14, 20, 14)
APP_ROOT = Path(__file__).resolve().parent
ICONS = APP_ROOT.parent / "quick-icons"
KEYS = ("1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm .'")
TABS = ("Home", "Download", "Library")
TRANSPORT = ("previous", "music", "next")
FILTERS = ("All sources", "MP3Juices", "Openverse", "Apple previews")


class Music:
    def __init__(self, screen):
        self.screen = screen
        self.tab = self.index = self.row = self.column = 0
        self.query = self.text = self.message = ""
        self.keyboard = None
        self.results = []
        self.source_filter = 0
        self.local_results = []
        self.playlist = None
        self.pending_track = None
        self.pick_playlist = False
        self.events = queue.SimpleQueue()
        self.job = None
        self.active_download = None
        self.downloads = {}
        self.bytes = (0, 0)
        self.refresh = 0
        self.queue_files = []
        self.now_playing = False
        self.transport_focus = 1
        self.cover_track = None
        self.cover = None
        self.set_tab(0)

    def set_tab(self, tab):
        self.tab, self.index, self.playlist = tab % 3, 0, None
        self.pick_playlist = False
        self.pending_track = None
        self.queue_files = store.audio_files() if self.tab != 1 else []
        if self.tab == 1:
            self.downloads = store.downloaded_files()

    def animating(self):
        return time.monotonic() >= self.refresh or not self.events.empty()

    def start_job(self, operation, argument):
        if self.job and self.job.is_alive():
            self.message = "Finish the current request first"
            return
        self.bytes = (0, 0)
        if operation == "download":
            self.active_download = store.download_key(argument)
        self.message = {"search": "Searching…", "preview": "Opening preview…", "download": "Downloading…"}[operation]

        def run():
            try:
                if operation == "search":
                    result = store.search(argument)
                elif operation == "preview":
                    result = store.preview(argument)
                else:
                    result = store.download(argument, lambda size, length: self.events.put(("progress", (size, length))))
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
                    ("Now Playing", "Open the music player", "music"),
                    ("Browse library", "Open your songs and playlists", "library")]
        if self.tab == 1:
            matches = [track for track in self.results if self.source_filter in (0, self.track_source(track))]
            provider_files = {self.saved_file(track) for track in matches}
            return [("Search music", self.query or "Songs, artists and saved files", "search"),
                    *((path.stem.split(" [")[0], "On this device", path)
                      for path in self.local_results if self.source_filter == 0 and path not in provider_files),
                    *((track["title"], self.track_detail(track), track) for track in matches)]
        lists = store.playlists()
        tracks = self.queue_files
        if self.playlist:
            result = []
            for entry in lists.get(self.playlist, []):
                if isinstance(entry, dict):
                    local = self.local_copy(entry)
                    detail = "On this device" if local else self.track_detail(entry)
                    result.append((entry["title"], detail, local or entry))
                elif isinstance(entry, str):
                    path = store.ROOT / entry
                    if path.is_file():
                        result.append((path.stem.split(" [")[0], "On this device", path))
            return result
        prefix = ([] if self.playlist else [("New playlist", "Create an offline playlist", "new"),
                   *((name, f"{len(paths)} tracks", ("playlist", name)) for name, paths in lists.items())])
        return prefix + [(path.stem.split(" [")[0], path.suffix[1:].upper(), path) for path in tracks]

    def local_copy(self, track):
        def key(value):
            return re.sub(r"[^\w]+", "", value.casefold())

        title = re.split(r"\s*\(feat\.", track["title"], maxsplit=1, flags=re.I)[0]
        artist = track["creator"].split(" & ")[0]
        title_key, artist_key = key(title), key(artist)
        for path in self.queue_files:
            context = key(str(path.relative_to(store.ROOT)))
            filename = key(re.sub(r"^\d+\s*[-_.]?\s*", "", path.stem))
            if artist_key in context and filename in (title_key, artist_key + title_key, title_key + artist_key):
                return path
        return None

    @staticmethod
    def track_source(track):
        if track.get("source") == "mp3juices":
            return 1
        return 3 if track.get("store_id") else 2

    def saved_file(self, track):
        return self.downloads.get(store.download_key(track))

    def row_action(self, value):
        if isinstance(value, dict):
            if value.get("store_id"):
                return "Preview"
            if self.saved_file(value):
                return "Downloaded"
            if self.active_download and self.active_download == store.download_key(value):
                return "Downloading…"
            return "Download"
        if isinstance(value, Path):
            if self.tab == 1 and value in self.downloads.values():
                return "Downloaded"
            return "Play"
        return "Search" if value == "search" else "Open"

    def track_detail(self, track):
        if self.track_source(track) == 1:
            duration = track.get("duration")
            return f"MP3Juices  ·  {duration}" if duration else "MP3Juices"
        artist = track.get("creator") or "Unknown artist"
        if track.get("store_id"):
            return f"{artist}  ·  Apple preview"
        return f"{artist}  ·  {track['license'].upper()} download"

    def input_text(self, purpose, value=""):
        self.keyboard, self.text, self.row, self.column = purpose, value, 0, 0

    def handle(self, key):
        try:
            return self.handle_button(key)
        except (OSError, ValueError) as error:
            self.message = str(error)
            return True

    def open_player(self, state):
        if state:
            self.message = ""
            self.now_playing = True
            self.transport_focus = 1

    def handle_player(self, key):
        if key == "back" or (key == "select" and self.transport_focus == -1):
            self.now_playing = False
        elif key == "up":
            self.transport_focus = -1
        elif key == "down" and self.transport_focus == -1:
            self.transport_focus = 1
        elif key in ("left", "right") and self.transport_focus >= 0:
            self.transport_focus = max(0, min(2, self.transport_focus + (1 if key == "right" else -1)))
        elif key == "select":
            store.player(TRANSPORT[self.transport_focus])
        elif key == "start":
            store.player("music")
        return True

    def handle_button(self, key):
        if self.now_playing:
            return self.handle_player(key)
        if self.keyboard:
            if key == "back":
                self.keyboard = None
            elif key == "start":
                purpose, self.keyboard = self.keyboard, None
                if purpose == "search" and self.text.strip():
                    self.query = self.text.strip()
                    self.set_tab(1)
                    terms = self.query.casefold().split()
                    self.local_results = [path for path in store.audio_files()
                                          if all(term in path.stem.casefold() for term in terms)]
                    self.results = []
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
        if key == "erase" and self.tab == 1:
            self.source_filter = (self.source_filter + 1) % len(FILTERS)
            self.index = 0
            return True
        rows = self.rows()
        if not rows:
            return True
        self.index %= len(rows)
        if key in ("up", "down"):
            self.index = (self.index + (1 if key == "down" else -1)) % len(rows)
        value = rows[self.index][2]
        if key == "edit" and not self.pick_playlist:
            entry = value
            if isinstance(value, dict) and not value.get("store_id"):
                entry = self.saved_file(value)
            if isinstance(entry, (Path, dict)):
                self.pending_track = entry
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
                if saved := self.saved_file(value):
                    self.open_player(store.player("play", saved))
                else:
                    self.start_job("preview" if value.get("store_id") else "download", value)
            elif isinstance(value, tuple):
                self.playlist, self.index = value[1], 0
            elif isinstance(value, Path):
                self.open_player(store.player("play", value, [row[2] for row in rows if isinstance(row[2], Path)]))
            elif value == "search":
                self.input_text("search", self.query)
            elif value == "music":
                self.open_player(store.current() or store.player("resume"))
            elif value == "library":
                self.set_tab(2)
        if key == "start":
            self.open_player(store.current() or store.player("resume"))
        return True

    def draw(self):
        while not self.events.empty():
            kind, data = self.events.get()
            if kind == "progress":
                self.bytes = data
            elif kind == "search":
                self.results = data
                if self.tab == 1 and not self.keyboard:
                    self.index = 1 if data or self.local_results else 0
                self.message = "" if data or self.local_results else "No matching tracks"
            elif kind == "download":
                self.bytes = (0, 0)
                self.active_download = None
                self.downloads = store.downloaded_files()
                self.queue_files = store.audio_files()
                self.message = "Downloaded to Library"
            elif kind == "preview":
                self.message = ""
                self.open_player(data)
            elif kind == "cover":
                if self.cover_track == data[0]:
                    self.cover = data[1]
            else:
                self.bytes = (0, 0)
                self.active_download = None
                self.message = data
        self.refresh = time.monotonic() + .75
        d = self.screen
        d.box(0, 0, 640, 480, BG)
        if self.now_playing:
            self.draw_player(store.current())
            return
        d.image(APP_ROOT / "music-mark.png", 23, 15, 29, 29)
        d.text("SourApple Music", 62, 16, 26, TEXT)
        d.text("L1 / R1", 615, 22, 14, MUTED, align="right")
        d.box(0, 99, 640, 1, LINE)
        for index, tab in enumerate(TABS):
            x = 23 + index * 115
            active = index == self.tab
            if active:
                d.box(x, 60, 106, 34, FOCUS)
                d.box(x, 97, 106, 2, ACCENT)
            d.text(tab, x + 53, 65, 18, TEXT if active else MUTED, align="center")

        if self.keyboard:
            self.draw_keyboard()
            return

        active = store.current()
        if self.tab == 0:
            self.draw_home()
        else:
            rows = self.rows()
            self.index = min(self.index, max(0, len(rows) - 1))
            start = max(0, min(self.index - 2, len(rows) - 5))
            if self.pick_playlist or self.playlist:
                label = "Add to playlist" if self.pick_playlist else self.playlist
            elif self.tab == 1:
                label = f"{FILTERS[self.source_filter]}  ·  {len(rows) - 1} results" if self.query else FILTERS[self.source_filter]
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
                action = self.row_action(value)
                show_action = focused or action in ("Downloaded", "Downloading…")
                width = 437 if show_action else 566
                d.text(title, 35, y + 2, 17, TEXT, max_width=width)
                d.text(detail, 35, y + 21, 14, MUTED, max_width=width)
                if show_action:
                    if action == "Downloaded":
                        d.box(497, y + 8, 109, 24, (26, 44, 29))
                    d.text(action, 600, y + 9, 14, ACCENT, align="right")
            if self.tab == 1 and not self.results and not self.query:
                d.text("Search by song title or artist.", 26, 205, 17, MUTED)
            elif self.tab == 1 and len(rows) == 1 and not self.message:
                d.text("No tracks from this source.", 26, 205, 17, MUTED)
            elif not rows:
                d.text("No songs in this playlist yet.", 26, 159, 18, MUTED)
                d.text("Press X on any saved song to add it.", 26, 187, 15, MUTED)

        size, total = self.bytes
        d.box(19, 371, 602, 72, SURFACE)
        d.box(19, 371, 602, 1, LINE)
        if total > 0:
            d.box(19, 371, min(602, int(602 * size / total)), 2, ACCENT)
        d.box(23, 384, 40, 40, FOCUS)
        d.image(ICONS / "music.png", 31, 391, 24, 24)
        title = (active.get("title") or Path(active["filename"]).stem.split(" [")[0]) if active else "Nothing playing"
        d.text(title, 76, 380, 18, TEXT, max_width=460)
        detail = self.message or ("Paused" if active.get("paused") else "Apple preview" if active.get("preview")
                                  else "Playing offline" if active else "Saved songs play offline")
        d.text(detail, 76, 406, 14, MUTED, max_width=460)
        d.image(ICONS / ("pause.png" if active and not active.get("paused") else "play.png"), 575, 390, 27, 27)
        hint = "A Select     Start Now Playing     B Back"
        if self.tab == 1:
            hint = "A Open     Y Source     X Add to playlist     B Back"
        elif self.tab == 2 and not self.pick_playlist:
            hint = "A Open     X Add to playlist     Start Now Playing     B Back"
        d.text(hint, 24, 453, 14, MUTED)

    def request_cover(self, filename):
        self.cover_track, self.cover = filename, None

        def load():
            try:
                path = store.cover_image(filename)
            except OSError:
                path = None
            self.events.put(("cover", (filename, path)))

        if filename:
            threading.Thread(target=load, daemon=True).start()

    def draw_player(self, active):
        d = self.screen
        rounded = import_module("game-panel").rounded
        filename = active.get("filename")
        if filename != self.cover_track:
            self.request_cover(filename)
        rounded(d, 22, 14, 89, 34, 8, FOCUS if self.transport_focus == -1 else SURFACE)
        d.text("‹  Back", 34, 21, 16, ACCENT if self.transport_focus == -1 else TEXT)
        d.text("Now Playing", 320, 22, 15, MUTED, align="center")
        d.image(APP_ROOT / "music-mark.png", 591, 16, 25, 25)
        if self.cover:
            d.image(self.cover, 220, 60, 200, 200)
        else:
            rounded(d, 220, 60, 200, 200, 10, (24, 31, 26))
            d.image(APP_ROOT / "music-mark.png", 276, 116, 88, 88)
        title = store.track_title(active) if active else "Nothing playing"
        d.text(title, 320, 271, 23, TEXT, align="center", max_width=540)
        if subtitle := active.get("artist") or ("Apple preview" if active.get("preview") else ""):
            d.text(subtitle, 320, 301, 15, MUTED, align="center", max_width=540)
        elapsed, duration = store.playback_position(active)
        rounded(d, 108, 330, 424, 5, 2, LINE)
        fill = min(424, round(424 * elapsed / duration)) if duration else 0
        if fill:
            rounded(d, 108, 330, fill, 5, min(2, fill // 2), ACCENT)
        d.text(f"{elapsed // 60}:{elapsed % 60:02}", 108, 342, 14, MUTED)
        d.text(f"{duration // 60}:{duration % 60:02}", 532, 342, 14, MUTED, align="right")
        playing = active and not active.get("paused")
        for index, icon in enumerate(("previous", "pause" if playing else "play", "next")):
            x = 225 + index * 95
            selected = index == self.transport_focus
            size = 52 if index == 1 else 43
            top = 377 + (52 - size) // 2
            rounded(d, x - size // 2, top, size, size, 10, FOCUS if selected else SURFACE)
            if selected:
                d.box(x - 8, top + size - 5, 16, 2, ACCENT)
            d.image(ICONS / f"{icon}.png", x - 13, top + (size - 26) // 2, 26, 26)
        d.text(self.message or "D-pad Choose     A Select     B Back", 320, 454, 14, MUTED, align="center")

    def draw_home(self):
        d = self.screen
        d.text("Your music", 23, 123, 38, TEXT)
        count = len(self.queue_files)
        lists = len(store.playlists())
        status = f"{count} {'song' if count == 1 else 'songs'}  ·  {lists} {'playlist' if lists == 1 else 'playlists'}"
        d.text(status, 26, 169, 17, MUTED)
        if not count:
            d.text("Search the catalog or copy your audio files to MUSIC.", 26, 195, 15, MUTED)
        for index, (title, _, _) in enumerate(self.rows()):
            y = 233 + index * 42
            focused = index == self.index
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
