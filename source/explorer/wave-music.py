"""Play music copied to the SD card's MUSIC folder."""
import fcntl
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

run = Path("/run")
root = Path("/mnt/mmc/MUSIC")
state_file = run / "waveos-music.json"
with (run / "waveos-music.lock").open("w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        state = {}
    tracks = sorted(path for path in root.rglob("*") if path.is_file()
                    and path.suffix.lower() in {".mp3", ".ogg", ".flac", ".wav", ".m4a", ".opus"})
    pid = state.get("pid")
    live = False
    if isinstance(pid, int):
        try:
            args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            live = b"/usr/bin/ffplay" in args and os.fsencode(state.get("filename", "")) in args
        except OSError:
            pass
    action = sys.argv[1]
    paused = bool(state.get("paused"))
    if action == "music" and live:
        os.kill(pid, signal.SIGCONT if paused else signal.SIGSTOP)
        state["paused"] = not paused
    elif tracks:
        index = next((i for i, path in enumerate(tracks) if str(path) == state.get("filename")), -1)
        if action == "next":
            index += 1
        elif action == "previous":
            index = index - 1 if index >= 0 else -1
        elif index < 0:
            index = 0
        if live:
            if paused:
                os.kill(pid, signal.SIGCONT)
            os.kill(pid, signal.SIGTERM)
        filename = tracks[index % len(tracks)]
        proc = subprocess.Popen(["/usr/bin/ffplay", "-nodisp", "-autoexit", "-loglevel", "error", str(filename)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        state = {"filename": str(filename), "pid": proc.pid, "paused": False}
    else:
        state = {}
    state_file.write_text(json.dumps(state))
    (run / "waveos-now-playing").write_text(
        (("Paused · " if state.get("paused") else "") + Path(state["filename"]).stem)
        if state else "No tracks in MUSIC")
