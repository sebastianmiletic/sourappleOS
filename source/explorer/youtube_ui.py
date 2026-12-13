"""Controller-first front door for public YouTube viewing."""

import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from controller_text import ControllerText
from home_pins import atomic

ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
FEATURED = (
    ("aqz-KE-bpKQ", "Big Buck Bunny", "Blender"),
    ("jNQXAC9IVRw", "Me at the zoo", "jawed"),
)
TIMEOUT = 18


def results(text):
    document = json.loads(text)
    if not isinstance(document, dict):
        return ()
    clips = {}
    for row in document.get("entries") or ():
        if not isinstance(row, dict):
            continue
        video = row.get("id")
        title = row.get("title")
        if isinstance(video, str) and ID.fullmatch(video) and isinstance(title, str):
            channel = row.get("channel") or row.get("uploader")
            clips[video] = (video, title[:120], channel[:75] if isinstance(channel, str) else "")
    return tuple(clips.values())


class YouTube:
    def __init__(self, screen, app_dir, request):
        self.screen = screen
        self.app_dir = app_dir
        self.request = request
        self.rows = FEATURED
        self.selected = 0
        self.keyboard = None
        self.query = ""
        self.message = ""
        self.job = None
        self.output = None
        self.deadline = 0

    def animating(self):
        return self.job is not None

    def close(self):
        if self.job is not None:
            if self.job.poll() is None:
                self.job.kill()
            self.job.wait()
            self.job = None
        if self.output is not None:
            self.output.close()
            self.output = None

    def search(self):
        query = self.keyboard.value.strip()
        self.close()
        self.keyboard = None
        if not query:
            return
        self.query = query
        self.output = tempfile.TemporaryFile()
        try:
            self.job = subprocess.Popen([str(self.app_dir / "yt-dlp"), "--ignore-config", "--flat-playlist",
                                         "--dump-single-json", "--no-warnings", "--socket-timeout", "6",
                                         "--retries", "0", "--", "ytsearch12:" + query],
                                        stdout=self.output, stderr=subprocess.DEVNULL)
            self.deadline = time.monotonic() + TIMEOUT
            self.message = "Searching YouTube…"
        except OSError:
            self.close()
            self.message = "Search is unavailable. Featured videos are still listed."

    def finish_search(self):
        if self.job is None:
            return
        code = self.job.poll()
        if code is None and time.monotonic() < self.deadline:
            return
        try:
            if code == 0:
                self.output.seek(0)
                clips = results(self.output.read(1024 * 1024))
                if clips:
                    self.rows, self.selected = clips, 0
                    self.message = f"Search results for {self.query}"
                    return
            self.message = "No search results received. Try again or browse featured videos."
        except (OSError, TypeError, ValueError):
            self.message = "YouTube search returned an unreadable response."
        finally:
            self.close()

    def handle(self, key):
        if self.keyboard:
            if key == "back":
                self.keyboard = None
            elif key == "start":
                self.search()
            else:
                self.keyboard.handle(key)
        elif key == "back":
            return False
        elif key in ("up", "down"):
            step = 1 if key == "down" else -1
            self.selected = max(0, min(len(self.rows) - 1, self.selected + step))
        elif key == "erase":
            self.keyboard = ControllerText(self.query)
        elif key == "select":
            atomic(self.request, self.rows[self.selected][0] + "\n")
            return False
        return True

    def draw(self):
        self.finish_search()
        d = self.screen
        d.box(0, 0, 640, 480, (13, 16, 24))
        d.text("YouTube", 24, 19, 25)
        d.draw_line(24, 60, 617, 60, (46, 53, 69))
        d.text(self.message or "Featured videos", 25, 77, 15, (164, 176, 202), max_width=586)
        start = max(0, min(self.selected - 2, len(self.rows) - 6))
        for index in range(start, min(start + 6, len(self.rows))):
            _, title, channel = self.rows[index]
            y = 108 + (index - start) * 53
            focused = index == self.selected
            d.rounded(24, y, 592, 46, 8, (47, 58, 82) if focused else (24, 29, 42))
            d.text("▶", 37, y + 11, 16, (239, 113, 120))
            d.text(title, 64, y + 3, 17, max_width=530)
            d.text(channel, 64, y + 24, 13, (164, 176, 202), max_width=530)
        d.draw_line(24, 443, 617, 443, (46, 53, 69))
        d.text("Up / Down Browse    A Watch    Y Search    B Exit", 25, 455, 15)
        if self.keyboard:
            self.keyboard.draw(d, "Search videos")
