"""Local music library and Openverse downloads for SourApple Music."""
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path("/mnt/mmc/MUSIC")
STATE = Path("/run/waveos-music.json")
NOW_PLAYING = Path("/run/waveos-now-playing")
SETTINGS = ROOT / ".sourapple"
DOWNLOADS = ROOT / "Downloads"
FORMATS = {".mp3", ".ogg", ".flac", ".wav", ".m4a", ".opus"}
MAX_AUDIO = 80 * 1024 * 1024
USER_AGENT = "SourApple Music/1.0"


def read_json(path, fallback):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def write_json(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            json.dump(values, out, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def audio_files():
    return sorted(path for path in ROOT.rglob("*") if path.suffix.casefold() in FORMATS and path.is_file())


def playlists():
    return read_json(SETTINGS / "playlists.json", {})


def save_playlist(name, track=None):
    name = name.strip()[:48]
    if not name:
        raise ValueError("Enter a playlist name.")
    data = playlists()
    files = data.setdefault(name, [])
    if track is not None:
        relative = str(Path(track).relative_to(ROOT))
        if relative not in files:
            files.append(relative)
    write_json(SETTINGS / "playlists.json", data)


def fetch(url):
    if urlparse(url).scheme != "https":
        raise ValueError("The source must use HTTPS.")
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=12)


def search(query):
    params = urlencode({"q": query, "category": "music", "page_size": 20, "source": "jamendo"})
    with fetch("https://api.openverse.org/v1/audio/?" + params) as response:
        payload = json.loads(response.read(1024 * 1024))
    tracks = []
    for track in payload.get("results", []):
        filetype = str(track.get("filetype")).lower()
        if track.get("source") == "jamendo" and filetype in {"mp31", "mp32", "mp33"}:
            filetype = "mp3"
        if (track.get("title") and track.get("license_url")
                and urlparse(track.get("url") or "").scheme == "https"
                and "." + filetype in FORMATS):
            tracks.append(dict(track, filetype=filetype))
    return tracks


def download(track, progress):
    original = track["url"]
    extension = "." + track["filetype"].lower()
    if extension not in FORMATS:
        raise ValueError("Unsupported audio format.")
    name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", track["title"]).strip()[:75] or "Track"
    key = hashlib.sha256(original.encode()).hexdigest()[:12]
    path = DOWNLOADS / f"{name} [{key}]{extension}"
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".download")
    try:
        with fetch(original) as response, temp.open("wb") as output:
            if urlparse(response.geturl()).scheme != "https" or response.headers.get_content_type().startswith("text/"):
                raise ValueError("The source did not return an audio file.")
            length = int(response.headers.get("Content-Length") or 0)
            total = 0
            while chunk := response.read(128 * 1024):
                total += len(chunk)
                if total > MAX_AUDIO:
                    raise ValueError("This track exceeds 80 MB.")
                output.write(chunk)
                progress(total, length)
            if length and total != length:
                raise ValueError("The download ended early.")
        probe = subprocess.run(["/usr/bin/ffprobe", "-v", "error", "-select_streams", "a:0",
                                "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(temp)],
                               check=True, capture_output=True, text=True, timeout=15)
        if "audio" not in probe.stdout:
            raise ValueError("The saved file did not contain audio.")
        temp.replace(path)
        write_json(SETTINGS / (key + ".json"), {
            "file": str(path.relative_to(ROOT)), "title": track["title"], "artist": track.get("creator"),
            "source": track.get("foreign_landing_url"), "license": track["license_url"],
        })
        return path
    finally:
        temp.unlink(missing_ok=True)


def current():
    state = read_json(STATE, {})
    pid = state.get("pid")
    if isinstance(pid, int):
        try:
            arguments = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            if b"/usr/bin/ffplay" in arguments and os.fsencode(state.get("filename", "")) in arguments:
                return state
        except OSError:
            pass
    return {}


def player(action, path=None, queue=None):
    with Path("/run/waveos-music.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = current()
        paths = [Path(item) for item in (queue or state.get("queue") or audio_files()) if Path(item).is_file()]
        if action == "music" and state:
            paused = state.get("paused", False)
            os.kill(state["pid"], signal.SIGCONT if paused else signal.SIGSTOP)
            state["paused"] = not paused
        elif action == "stop":
            if state:
                os.kill(state["pid"], signal.SIGCONT)
                os.kill(state["pid"], signal.SIGTERM)
            state = {}
        elif paths:
            index = paths.index(Path(state["filename"])) if state and Path(state["filename"]) in paths else -1
            offset = -1 if action == "previous" else 1
            selected = Path(path) if path else paths[(index + offset) % len(paths)]
            if not selected.is_file() or not selected.is_relative_to(ROOT):
                raise ValueError("The song is no longer in Music.")
            if state:
                os.kill(state["pid"], signal.SIGCONT)
                os.kill(state["pid"], signal.SIGTERM)
            env = dict(os.environ)
            env.pop("LD_PRELOAD", None)
            env.setdefault("XDG_RUNTIME_DIR", "/run")
            env.setdefault("PIPEWIRE_RUNTIME_DIR", "/run")
            proc = subprocess.Popen(["/usr/bin/ffplay", "-nodisp", "-autoexit", "-loglevel", "error", str(selected)],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True, env=env)
            state = {"pid": proc.pid, "filename": str(selected), "paused": False,
                     "queue": [str(item) for item in paths], "started": time.monotonic()}
        write_json(STATE, state)
        title = Path(state["filename"]).stem.split(" [")[0] if state else "No tracks"
        NOW_PLAYING.write_text(("Paused · " if state.get("paused") else "") + title)
        return state
