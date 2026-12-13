"""Local music library and Openverse downloads for SourApple Music."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import math
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path("/mnt/mmc/MUSIC")
STATE = Path("/run/waveos-music.json")
NOW_PLAYING = Path("/run/waveos-now-playing")
PLAYER_LOCK = Path("/run/waveos-music.lock")
WATCHER_LOCK = Path("/run/waveos-music-watcher.lock")
SETTINGS = ROOT / ".sourapple"
DOWNLOADS = ROOT / "Downloads"
MUSIC_VOLUME = SETTINGS / "volume"
FORMATS = {".mp3", ".ogg", ".flac", ".wav", ".m4a", ".opus"}
MAX_AUDIO = 80 * 1024 * 1024
USER_AGENT = "SourApple Music/1.0"


def read_json(path, fallback):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def music_volume():
    try:
        return min(100, max(0, int(MUSIC_VOLUME.read_text())))
    except (OSError, ValueError):
        return 100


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
        if isinstance(track, dict):
            entry = {key: track[key] for key in ("title", "creator", "store_id", "store_url") if key in track}
            exists = any(isinstance(item, dict) and item.get("store_id") == entry["store_id"] for item in files)
        else:
            entry = str(Path(track).relative_to(ROOT))
            exists = entry in files
        if not exists:
            files.append(entry)
    write_json(SETTINGS / "playlists.json", data)


def fetch(url):
    if urlparse(url).scheme != "https":
        raise ValueError("The source must use HTTPS.")
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=12)


def open_music(query, source=None):
    params = {"q": query, "category": "music", "page_size": 20}
    if source:
        params["source"] = source
    with fetch("https://api.openverse.org/v1/audio/?" + urlencode(params)) as response:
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


def store_music(query=None, store_id=None):
    params = {"country": "au", "entity": "song"}
    if store_id:
        params["id"] = store_id
    else:
        params.update(term=query, limit=30)
    endpoint = "lookup" if store_id else "search"
    with fetch("https://itunes.apple.com/" + endpoint + "?" + urlencode(params)) as response:
        payload = json.loads(response.read(2 * 1024 * 1024))
    results = []
    for row in payload.get("results", []):
        preview_url = urlparse(row.get("previewUrl", ""))
        host = preview_url.hostname or ""
        preview = (preview_url.geturl() if preview_url.scheme == "https" and
                   (host.endswith(".itunes.apple.com") or host.endswith(".mzstatic.com")) else "")
        if row.get("kind") == "song" and row.get("trackId"):
            results.append({
                "title": row["trackName"], "creator": row["artistName"], "store_id": row["trackId"],
                "store_url": row.get("trackViewUrl", ""), "preview": preview,
            })
    return results


VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
MP3_SITE = "https://v18.mp3juices.click"
MP3_FRAME = "https://ac.insvid.com"


def mp3_json(url, origin, referer, payload=None):
    command = ["curl", "-fsS", "--proto", "=https", "--max-time", "12",
               "--max-filesize", "2097152", "-H", "Origin: " + origin, "-e", referer, url]
    if payload is not None:
        command.extend(["-H", "Content-Type: application/json", "-d", json.dumps(payload)])
    try:
        reply = subprocess.run(command, check=True, capture_output=True, timeout=14)
        result = json.loads(reply.stdout)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        return result
    except (subprocess.SubprocessError, OSError, ValueError) as error:
        raise OSError("MP3Juices did not respond. Try again in a moment.") from error


def mp3_search(query):
    endpoint = "https://test.insvid.com/search/?" + urlencode({"q": query})
    response = mp3_json(endpoint, MP3_SITE, MP3_SITE + "/convert")
    tracks = []
    items = response.get("items")
    if not isinstance(items, list):
        return tracks
    for row in items:
        if not isinstance(row, dict):
            continue
        identifier = row.get("id", "")
        title = row.get("title")
        if isinstance(identifier, str) and VIDEO_ID.fullmatch(identifier) and isinstance(title, str) and title.strip():
            tracks.append({"title": title.strip(), "video_id": identifier, "duration": row.get("duration", ""),
                           "source": "mp3juices"})
    return tracks


def convert_mp3(track):
    identifier = track.get("video_id", "")
    if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier):
        raise ValueError("Invalid MP3Juices video.")
    payload = {"id": identifier, "fileType": "mp3"}
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        result = mp3_json(MP3_FRAME + "/converter", MP3_FRAME, MP3_FRAME + "/button", payload)
        if result.get("status") == "ok":
            url = urlparse(result.get("link") or "")
            if url.scheme == "https" and (url.hostname or "").endswith(".123tokyo.xyz"):
                return url.geturl()
            raise ValueError("MP3Juices returned an unrecognized download address.")
        if result.get("status") == "fail" and result.get("error") != "Retry" and result.get("msg") != "Retry again":
            raise ValueError("MP3Juices could not convert this track.")
        time.sleep(3)
    raise OSError("The MP3Juices conversion did not finish. Try again later.")


def search(query):
    errors = []
    sources = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for task in (pool.submit(mp3_search, query), pool.submit(store_music, query),
                     pool.submit(open_music, query), pool.submit(open_music, query, "jamendo")):
            try:
                sources.append(task.result())
            except (OSError, ValueError) as error:
                errors.append(error)
                sources.append([])
    if len(errors) == len(sources):
        raise OSError("Music search is unavailable. Check Wi-Fi and try again.")
    mp3, catalog, downloadable, jamendo = sources
    licensed = {track["url"]: track for track in [*jamendo, *downloadable]}
    return [*mp3, *licensed.values(), *catalog]


def preview(track):
    url = track.get("preview")
    if not url:
        results = store_music(store_id=track["store_id"])
        url = results[0].get("preview") if results else None
    if not url:
        raise ValueError("Preview unavailable. Import a purchased audio file to play offline.")
    return player("preview", url, title=track["title"])


def download_identity(track):
    if track.get("source") == "mp3juices":
        identifier = track.get("video_id", "")
        if not isinstance(identifier, str) or not VIDEO_ID.fullmatch(identifier):
            raise ValueError("Invalid MP3Juices video.")
        return "https://www.youtube.com/watch?v=" + identifier
    if track.get("license_url") and isinstance(track.get("url"), str):
        return track["url"]
    return None


def download_key(track):
    identity = download_identity(track)
    return hashlib.sha256(identity.encode()).hexdigest()[:12] if identity else None


def downloaded_files():
    files = {}
    for path in DOWNLOADS.iterdir() if DOWNLOADS.is_dir() else ():
        match = re.search(r" \[([a-f0-9]{12})\]$", path.stem)
        if match and path.suffix.casefold() in FORMATS and path.is_file() and path.stat().st_size > 0:
            files[match[1]] = path
    return files


def download(track, progress):
    identity = download_identity(track)
    if not identity:
        raise ValueError("This source offers a preview only.")
    key = download_key(track)
    already_saved = downloaded_files().get(key)
    if already_saved:
        return already_saved
    via_mp3 = track.get("source") == "mp3juices"
    extension = ".mp3" if via_mp3 else "." + track["filetype"].lower()
    if extension not in FORMATS:
        raise ValueError("Unsupported audio format.")
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", track["title"]).strip()[:75] or "Track"
    path = DOWNLOADS / f"{name} [{key}]{extension}"
    original = convert_mp3(track) if via_mp3 else identity
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".download")
    try:
        with fetch(original) as response, temp.open("wb") as output:
            final = urlparse(response.geturl())
            if (final.scheme != "https" or response.headers.get_content_type().startswith("text/")
                    or via_mp3 and not (final.hostname or "").endswith(".123tokyo.xyz")):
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
            "source": identity if via_mp3 else track.get("foreign_landing_url"),
            "license": track.get("license_url"),
        })
        return path
    finally:
        temp.unlink(missing_ok=True)


def player_alive(state):
    pid = state.get("pid")
    if type(pid) is not int or pid <= 1:
        return False
    try:
        arguments = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    if not arguments or os.fsencode(state.get("filename", "")) not in arguments:
        return False
    if state.get("socket"):
        return (arguments[0] == b"/usr/bin/mpv"
                and os.fsencode("--input-ipc-server=" + state["socket"]) in arguments)
    return arguments[0] == b"/usr/bin/ffplay"


def current():
    state = read_json(STATE, {})
    return state if player_alive(state) else {}


def mpv_command(state, *command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(.5)
        connection.connect(state["socket"])
        connection.sendall(json.dumps({"command": command, "request_id": 1}).encode() + b"\n")
        with connection.makefile("rb") as replies:
            for line in replies:
                reply = json.loads(line)
                if reply.get("request_id") == 1:
                    if reply["error"] != "success":
                        raise OSError(reply["error"])
                    return reply.get("data")
    raise OSError("The music player closed its control connection")


def playback_position(state, now=None):
    if not state:
        return 0, 0
    now = time.monotonic() if now is None else now
    elapsed = max(0, (state.get("paused_at") or now) - state.get("started", now))
    duration = max(0, state.get("duration", 0))
    return int(min(elapsed, duration) if duration else elapsed), math.ceil(duration)


def track_metadata(path):
    match = re.search(r" \[([a-f0-9]{12})\]$", Path(path).stem)
    return read_json(SETTINGS / (match[1] + ".json"), {}) if match else {}


def cover_image(filename):
    path = Path(filename)
    if not path.is_file() or not path.is_relative_to(ROOT):
        return None
    match = re.search(r" \[([a-f0-9]{12})\]$", path.stem)
    if match:
        catalog_art = SETTINGS / (match[1] + ".png")
        if catalog_art.is_file():
            return catalog_art
    key = hashlib.sha256(os.fsencode(path) + str(path.stat().st_mtime_ns).encode()).hexdigest()[:20]
    cache = SETTINGS / "art"
    cache.mkdir(parents=True, exist_ok=True)
    image = cache / (key + ".png")
    if image.is_file():
        return image
    with tempfile.TemporaryDirectory(dir=cache) as directory:
        temp = Path(directory) / "cover.png"
        try:
            subprocess.run(
                ["/usr/bin/ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", "0:v:0",
                 "-frames:v", "1", "-vf",
                 "scale=240:240:force_original_aspect_ratio=increase,crop=240:240", str(temp)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=4,
                env=playback_environment())
        except (OSError, subprocess.SubprocessError):
            return None
        temp.replace(image)
    return image


def track_title(state):
    return state.get("title") or Path(state["filename"]).stem.split(" [")[0]


def publish_playback(state):
    elapsed, duration = playback_position(state)
    paused = bool(state.get("paused"))
    label = ("Paused · " if paused else "") + track_title(state) if state else "No tracks"
    label = " ".join(label.splitlines()).encode()[:92].decode("utf-8", errors="ignore")
    temporary = NOW_PLAYING.with_suffix(".next")
    temporary.write_text(f"{label}\n{elapsed} {duration} {int(bool(state) and not paused)}\n")
    temporary.replace(NOW_PLAYING)


def playback_environment():
    env = dict(os.environ)
    for name in ("LD_PRELOAD", "LD_LIBRARY_PATH"):
        env.pop(name, None)
    # Use muOS's shared PipeWire-backed ALSA output, including during emulation.
    env.update(XDG_RUNTIME_DIR="/run", PIPEWIRE_RUNTIME_DIR="/run", SDL_AUDIODRIVER="alsa")
    return env


def probe_duration(path):
    try:
        result = subprocess.run(["/usr/bin/ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", str(path)], capture_output=True, text=True,
                                check=True, timeout=3, env=playback_environment())
        duration = float(result.stdout.strip())
        return duration if math.isfinite(duration) and duration > 0 else 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def start_track(selected, paths, *, title=None, preview=False, position=0, paused=False):
    duration = 0 if preview else probe_duration(selected)
    endpoint = str(Path(tempfile.mkdtemp(prefix="sourapple-mpv-", dir=STATE.parent)) / "control")
    environment = playback_environment()
    audio_options = []
    try:
        sink = subprocess.run(["/usr/bin/wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"],
                              capture_output=True, text=True, timeout=.5, env=environment)
        if 'node.name = "bluez_output.' in sink.stdout:
            audio_options = ["--audio-buffer=0.08", "--alsa-buffer-time=40000"]
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        proc = subprocess.Popen(
            ["/usr/bin/mpv", "--no-config", "--no-terminal", "--no-video", "--ao=alsa",
             *audio_options, "--audio-stream-silence=yes", f"--input-ipc-server={endpoint}",
             f"--volume={music_volume()}",
             f"--start={position:.3f}", f"--pause={'yes' if paused else 'no'}", "--", str(selected)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, env=environment)
    except OSError:
        Path(endpoint).parent.rmdir()
        raise
    now = time.monotonic()
    metadata = {} if preview else track_metadata(selected)
    state = {"pid": proc.pid, "socket": endpoint, "filename": str(selected), "paused": paused,
             "queue": [str(item) for item in paths], "started": now - position,
             "title": title or metadata.get("title"), "artist": metadata.get("artist"),
             "preview": preview, "duration": duration}
    if paused:
        state["paused_at"] = now
    deadline = now + 1
    while not Path(endpoint).exists() and proc.poll() is None and time.monotonic() < deadline:
        time.sleep(.02)
    if not Path(endpoint).exists() or proc.poll() is not None:
        stop_track(state)
        raise OSError("Could not start the music player")
    return state


def remove_socket(state):
    if endpoint := state.get("socket"):
        path = Path(endpoint)
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass


def stop_track(state):
    if player_alive(state):
        if state.get("socket"):
            try:
                mpv_command(state, "quit")
            except OSError:
                pass
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if not player_alive(state):
                break
            try:
                os.kill(state["pid"], sig)
            except ProcessLookupError:
                break
            for _ in range(10):
                if not player_alive(state):
                    break
                time.sleep(.02)
        if player_alive(state):
            raise OSError("The previous music player is still stopping")
    remove_socket(state)


def set_paused(state, paused):
    if not state or bool(state.get("paused")) == paused:
        return state
    now = time.monotonic()
    if not state.get("socket"):
        position, _ = playback_position(state, now)
        stop_track(state)
        return start_track(state["filename"], state["queue"], title=state.get("title"),
                           preview=state.get("preview", False), position=position, paused=paused)
    mpv_command(state, "set_property", "pause", paused)
    now = time.monotonic()
    if paused:
        state["paused_at"] = now
    else:
        state["started"] += now - state.pop("paused_at", now)
    state["paused"] = paused
    return state


def start_watcher():
    subprocess.Popen([sys.executable, str(Path(__file__).with_name("wave-music.py")), "watch"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=playback_environment())


def watcher_active():
    with WATCHER_LOCK.open("a") as watcher:
        try:
            fcntl.flock(watcher, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def next_queued_track(state, now=None):
    if (not state.get("duration") or state.get("preview") or state.get("paused")
            or playback_position(state, now)[0] + 2 < state["duration"]):
        return None
    paths = state.get("queue", [])
    if state["filename"] not in paths:
        return None
    index = paths.index(state["filename"])
    return next((Path(item) for item in paths[index + 1:] if Path(item).is_file()), None)


def watch_player():
    with WATCHER_LOCK.open("a") as watcher:
        try:
            fcntl.flock(watcher, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        from music_bluetooth import run
        bluetooth_stop = threading.Event()
        bluetooth = threading.Thread(target=run, args=(bluetooth_stop,), daemon=True)
        bluetooth.start()
        try:
            while True:
                with PLAYER_LOCK.open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    state = current()
                    if not state:
                        previous = read_json(STATE, {})
                        selected = next_queued_track(previous)
                        remove_socket(previous)
                        try:
                            state = start_track(selected, previous["queue"]) if selected else {}
                        except OSError:
                            state = {}
                        write_json(STATE, state)
                    publish_playback(state)
                    if not state:
                        fcntl.flock(watcher, fcntl.LOCK_UN)
                        return
                time.sleep(1)
        finally:
            bluetooth_stop.set()


def player(action, path=None, queue=None, *, title=None):
    with PLAYER_LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = current()
        if action in ("music", "pause", "resume") and state:
            state = set_paused(state, action == "pause" or (action == "music" and not state.get("paused")))
        elif action == "pause":
            return state
        elif action == "stop":
            stop_track(state or read_json(STATE, {}))
            state = {}
        else:
            paths = [Path(item) for item in (queue or state.get("queue") or audio_files()) if Path(item).is_file()]
            if action == "preview":
                selected = path
            elif path or paths:
                if path:
                    selected = Path(path)
                else:
                    previous = Path(state["filename"]) if state else None
                    if previous in paths:
                        index = paths.index(previous) + (-1 if action == "previous" else 1)
                    else:
                        index = -1 if action == "previous" else 0
                    selected = paths[index % len(paths)]
                if not selected.is_file() or not selected.is_relative_to(ROOT):
                    raise ValueError("The song is no longer in Music.")
                if selected not in paths:
                    paths.insert(0, selected)
            else:
                selected = None
            if selected:
                stop_track(read_json(STATE, {}) if not state else state)
                state = {}
                write_json(STATE, state)
                try:
                    state = start_track(selected, paths, title=title, preview=action == "preview")
                except OSError:
                    publish_playback(state)
                    raise
        write_json(STATE, state)
        publish_playback(state)
        if state and not watcher_active():
            start_watcher()
        return state
