"""SourApple's local controller PIN and display lock."""

import fcntl
import hashlib
import hmac
import importlib
import json
import math
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import secrets
import select
import signal
import socket
import subprocess
import sys
import time

from home_pins import HOME, atomic, layout

CONFIG = Path("/opt/muos/config/sourapple/lock.json")
APPEARANCE = CONFIG.with_name("lock-appearance.json")
CHANNEL = Path("/run/sourapple-lock.sock")
READY = Path("/run/sourapple-lock.ready")
OWNER = Path("/run/sourapple-frontend.pid")
IDLE_MARKER = Path("/run/muos/is_idle")
IDLE_STATE = Path("/run/muos/idle_state")
SAVER_MARKER = Path("/run/sourapple-manual-saver")
KEYS = {"up": "1", "right": "2", "down": "3", "left": "4"}
BASE = (16, 20, 29)
CARD = (24, 31, 45)
LINE = (63, 74, 94)
TEXT = (237, 242, 249)
MUTED = (178, 190, 212)
ACCENT = (187, 209, 242)
ERROR = (245, 153, 161)
WIDTH = 640
HEIGHT = 480
LOCK_IDLE_SECONDS = 60
SHUTDOWN_COMMAND = ("/opt/muos/script/mux/quit.sh", "poweroff", "frontend")


FONT_CHOICES = {
    "Bold": "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    "Noto Sans": "/opt/muos/share/font/NotoSans/NotoSans-SemiBold.ttf",
    "Departure Mono": "/opt/muos/share/font/internal/Departure Mono.ttf",
    "Orbitron": "/opt/muos/share/font/internal/Orbitron.ttf",
    "EB Garamond": "/opt/muos/share/font/internal/EB Garamond.ttf",
    "Inter": "/opt/muos/share/font/internal/Inter.ttf",
}
APPEARANCE_CHOICES = {
    "display": ("Time and date", "Time only", "Date only", "None"),
    "font": tuple(FONT_CHOICES),
    "size": ("Large", "Medium", "Small"),
    "dim": ("Off", "Light", "Medium", "Dark"),
}
APPEARANCE_LABELS = {"display": "Show", "font": "Clock font", "size": "Clock size", "dim": "Wallpaper dimming"}

def appearance():
    try:
        saved = json.loads(APPEARANCE.read_text())
        if not isinstance(saved, dict):
            saved = {}
    except (OSError, ValueError):
        saved = {}
    return {key: saved.get(key) if saved.get(key) in values else values[0]
            for key, values in APPEARANCE_CHOICES.items()}

def digest(code, salt):
    return hashlib.scrypt(code.encode("ascii"), salt=salt, n=16384, r=8, p=1).hex()


def store_code(code):
    if len(code) not in (4, 6) or any(key not in KEYS.values() for key in code):
        raise ValueError("Choose four or six D-pad presses")
    salt = secrets.token_bytes(16)
    atomic(CONFIG, json.dumps({"length": len(code), "salt": salt.hex(), "hash": digest(code, salt)}))


def read_code():
    fields = json.loads(CONFIG.read_text())
    length = fields["length"]
    salt, hashed = bytes.fromhex(fields["salt"]), bytes.fromhex(fields["hash"])
    if length not in (4, 6) or len(salt) != 16 or len(hashed) != 64:
        raise ValueError("Invalid lock settings")
    return fields


def matches(code, fields):
    return len(code) == fields["length"] and hmac.compare_digest(
        digest(code, bytes.fromhex(fields["salt"])), fields["hash"])


def wallpaper():
    name = layout().get("wall", "")
    if name.startswith("wall-") and Path(name).name == name:
        choice = HOME / "wallpapers" / name
        if choice.is_file():
            return choice
    return HOME.parent / "640x480/image/wall/default.png"


def fade(screen, alpha):
    import display as gfx

    blend = gfx.api(gfx.SDL, "SDL_SetRenderDrawBlendMode", gfx.I, gfx.P, gfx.I)
    blend(screen.renderer, 1)
    gfx.color(screen.renderer, 8, 13, 23, alpha)
    gfx.rect(screen.renderer, gfx.C.byref(gfx.Rect(0, 0, WIDTH, HEIGHT)))
    blend(screen.renderer, 0)


def dots(screen, x, y, length, entered, pulse=0, error=False):
    for index in range(length):
        current = x + (index - (length - 1) / 2) * 30
        size = 10 if index < entered else 8
        if index == entered - 1:
            size += pulse
        tint = ERROR if error else ACCENT if index < entered else LINE
        screen.rounded(round(current - size / 2), y - size // 2, size, size, size // 2, tint)


class Entry:
    def __init__(self, length):
        self.length = length
        self.code = ""
        self.last = 0.0

    def handle(self, key):
        if key in KEYS and len(self.code) < self.length:
            self.code += KEYS[key]
            self.last = time.monotonic()
        elif key == "edit":
            self.code = self.code[:-1]
        return len(self.code) == self.length


class LockSetup:
    def __init__(self, screen):
        self.screen = screen
        try:
            self.saved = read_code()
        except FileNotFoundError:
            self.saved = None
        self.index = 0
        self.step = "options"
        self.message = ""
        self.entry = None
        self.pending = None
        self.failures = 0
        self.cooldown = 0.0
        self.style = appearance()

    def animating(self):
        return self.entry is not None and time.monotonic() - self.entry.last < .22

    def pin_options(self):
        return ("Change PIN", "Turn off lock screen") if self.saved else ("Set a 4-digit PIN",)

    def options(self):
        return (*self.pin_options(), *APPEARANCE_LABELS.values())

    def change_appearance(self, delta):
        key = tuple(APPEARANCE_CHOICES)[self.index - len(self.pin_options())]
        values = APPEARANCE_CHOICES[key]
        self.style[key] = values[(values.index(self.style[key]) + delta) % len(values)]
        atomic(APPEARANCE, json.dumps(self.style))

    def handle_entry(self, key):
        if not self.entry.handle(key):
            return
        code = self.entry.code
        if self.step == "verify":
            if not matches(code, self.saved):
                self.failures += 1
                self.cooldown = time.monotonic() + (15 if self.failures >= 5 else 0)
                self.message = "Try again in 15 seconds" if self.failures >= 5 else "Incorrect PIN"
                self.entry = Entry(self.saved["length"])
                return
            self.failures = 0
            if self.index == 1:
                CONFIG.unlink(missing_ok=True)
                self.saved = None
                self.step, self.index = "options", 0
                self.message = "Lock screen turned off"
                self.entry = None
            else:
                self.step, self.entry = "new", Entry(4)
        elif self.step == "new":
            self.pending = code
            self.step, self.entry = "confirm", Entry(len(code))
        elif code == self.pending:
            store_code(code)
            self.saved = read_code()
            self.step, self.entry, self.pending = "options", None, None
            self.message = "Lock screen enabled"
        else:
            self.message = "PINs didn’t match. Enter a new one."
            self.step, self.entry, self.pending = "new", Entry(len(code)), None

    def handle(self, key):
        if key == "back":
            if self.step == "options":
                return False
            self.step, self.entry, self.pending = "options", None, None
            self.message = ""
        elif self.entry:
            if time.monotonic() >= self.cooldown:
                self.message = ""
                self.handle_entry(key)
        elif key in ("up", "down"):
            self.index = (self.index + (-1 if key == "up" else 1)) % len(self.options())
        elif self.index >= len(self.pin_options()) and key in ("left", "right", "select"):
            self.change_appearance(-1 if key == "left" else 1)
        elif key == "select":
            self.message = ""
            if self.step == "options" and self.saved:
                self.step, self.entry = "verify", Entry(self.saved["length"])
            else:
                self.step, self.entry = "new", Entry(4)
        return True

    def draw(self):
        d = self.screen
        d.box(0, 0, WIDTH, HEIGHT, BASE)
        d.rounded(12, 7, 616, 43, 13, CARD)
        d.text("Lock Screen", 28, 14, 23, TEXT)
        d.text("On" if self.saved else "Off", 610, 19, 15, ACCENT if self.saved else MUTED, align="right")
        if self.entry:
            heading = {"verify": "Enter your current PIN", "new": "Create a PIN", "confirm": "Repeat your PIN"}[self.step]
            d.text(heading, 320, 122, 26, TEXT, align="center")
            d.rounded(170, 184, 300, 82, 16, CARD)
            pulse = max(0, int(5 * (1 - (time.monotonic() - self.entry.last) / .22)))
            dots(d, 320, 224, self.entry.length, len(self.entry.code), pulse=pulse, error=bool(self.message))
            d.text("Up 1      Right 2      Down 3      Left 4", 320, 288, 16, MUTED, align="center")
            d.text(self.message, 320, 336, 16, ERROR, align="center")
            d.text("D-pad Enter     X Erase     B Cancel", 24, 451, 15, MUTED)
        else:
            options = self.options()
            for index, label in enumerate(options):
                y = 66 + index * 48
                if self.index == index:
                    d.rounded(20, y, 600, 43, 10, (51, 59, 78))
                d.text(label, 36, y + 10, 19, TEXT)
                if index >= len(self.pin_options()):
                    key = tuple(APPEARANCE_CHOICES)[index - len(self.pin_options())]
                    d.text(self.style[key], 603, y + 12, 16, MUTED, align="right")
            d.text(self.message, 25, 397, 16, ACCENT)
            d.draw_line(20, 436, 620, 436, LINE)
            d.text("A Select   Left / Right Change   B Back", 25, 450, 16, MUTED)


def process_state(pid):
    try:
        return (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return []


@contextmanager
def pause_frontend(wake):
    stopped = {}
    try:
        if wake:
            owner = int(OWNER.read_text())
            command = (Path("/proc") / str(owner) / "cmdline").read_bytes().split(b"\0")
            if b"/opt/muos/script/mux/frontend.sh" not in command:
                raise OSError("Could not identify the active frontend session")
            for path in Path("/proc").iterdir():
                if not path.name.isdecimal():
                    continue
                pid = int(path.name)
                state = process_state(pid)
                # A regular frontend launches all of its renderers in its own session.
                if len(state) <= 19 or int(state[3]) != owner or state[0] in "TtZX":
                    continue
                try:
                    os.kill(pid, signal.SIGSTOP)
                    stopped[pid] = state[19]
                except ProcessLookupError:
                    continue
        yield
    finally:
        for pid, identity in stopped.items():
            state = process_state(pid)
            if len(state) > 19 and state[19] == identity:
                try:
                    os.kill(pid, signal.SIGCONT)
                except ProcessLookupError:
                    continue


def frame_transport(screen, panel):
    import display as gfx

    mode = panel.framebuffer_mode()
    if mode is None:
        raise OSError("Unsupported framebuffer")
    bits, stride, offset = mode
    pixel_format = gfx.api(gfx.SDL, "SDL_MasksToPixelFormatEnum", gfx.U, gfx.I, gfx.U, gfx.U, gfx.U, gfx.U)
    read = gfx.api(gfx.SDL, "SDL_RenderReadPixels", gfx.I, gfx.P, gfx.P, gfx.U, gfx.P, gfx.I)
    masks = (0xff0000, 0x00ff00, 0x0000ff) if bits == 32 else (0xf800, 0x07e0, 0x001f)
    fmt = pixel_format(bits, *masks, 0)
    pixels = (gfx.B * (stride * HEIGHT))()
    fd = os.open("/dev/fb0", os.O_RDWR)
    position = offset * stride
    original = os.pread(fd, len(pixels), position)

    def paint():
        if read(screen.renderer, None, fmt, pixels, stride) != 0:
            raise OSError("Could not render the lock screen")
        os.pwrite(fd, pixels, position)

    return fd, position, original, paint


def draw_lock(d, image, entry, now, invalid, retry, unlock, reduced, style=None):
    d.box(0, 0, WIDTH, HEIGHT, BASE)
    d.image(image, 0, 0, WIDTH, HEIGHT)
    style = appearance() if style is None else style
    fade(d, {"Medium": 96, "Light": 48, "Dark": 140, "Off": 0}[style["dim"]])
    stamp = datetime.now()
    show_clock = style["display"] in ("Time and date", "Time only")
    show_date = style["display"] in ("Time and date", "Date only")
    if show_date:
        d.text(stamp.strftime("%A, %d %B").replace(", 0", ", "), 320,
               145 if show_clock else 205, 20 if show_clock else 30, TEXT, align="center")
    if show_clock:
        size = {"Large": 94, "Medium": 82, "Small": 68}[style["size"]]
        clock_font = d.font_face(Path(FONT_CHOICES[style["font"]]), size)
        if not clock_font:
            clock_font = d.font_face(Path(FONT_CHOICES["Bold"]), size)
        d.text(stamp.strftime("%H:%M"), 320, 175 if show_date else 185, size, TEXT, face=clock_font, align="center")
    elapsed = now - invalid
    shake = round(math.sin(elapsed * 50) * 10 * (1 - elapsed / .36)) if not reduced and 0 <= elapsed < .36 else 0
    pulse = max(0, int(5 * (1 - (now - entry.last) / .22))) if not reduced else 0
    for index in range(entry.length):
        x = round(320 + shake + (index - (entry.length - 1) / 2) * 30)
        filled = index < len(entry.code)
        size = 11 + (pulse if index == len(entry.code) - 1 else 0) if filled else 11
        tint = ERROR if elapsed < .36 else TEXT
        d.rounded(x - size // 2, 390 - size // 2, size, size, size // 2, tint)
        if not filled and elapsed >= .36:
            d.rounded(x - 3, 387, 7, 7, 3, BASE)
    if retry - invalid > 1 and now < retry:
        d.text(f"Try again in {math.ceil(retry - now)} s", 320, 430, 15, TEXT, align="center")
    if unlock and not reduced:
        fade(d, min(240, round((now - unlock) * 1000)))


def display_is_idle():
    if IDLE_MARKER.exists() or SAVER_MARKER.exists():
        return True
    try:
        return IDLE_STATE.read_text().strip() == "1"
    except OSError:
        return False


def restore_active_display():
    """Use the firmware's normal wake operation, including saved brightness."""
    SAVER_MARKER.unlink(missing_ok=True)
    try:
        subprocess.run(["/bin/sh", "-c", ". /opt/muos/script/var/display.sh; DISPLAY_ACTIVE"],
                       check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Lock screen wake: {error}", file=sys.stderr)
        return False


def lock_idle_expired(now, last_activity, unlocking):
    return not unlocking and now - last_activity >= LOCK_IDLE_SECONDS


def lock(wake):
    if not CONFIG.is_file():
        return
    import display as gfx
    from browse import HomeInput

    panel = importlib.import_module("game-panel")
    settings = read_code()
    style = appearance()
    parent = os.getppid()
    reduced = gfx.read("/opt/muos/config/settings/visual/reduce_motion") == "1"
    with open("/run/sourapple-lock.lease", "a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | (fcntl.LOCK_NB if wake else 0))
        except BlockingIOError:
            return
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as receiver:
            CHANNEL.unlink(missing_ok=True)
            READY.unlink(missing_ok=True)
            receiver.bind(os.fspath(CHANNEL))
            CHANNEL.chmod(0o600)
            controller = HomeInput()
            grabbed = False
            screen = None
            fb = None
            try:
                if controller.fd is not None:
                    try:
                        fcntl.ioctl(controller.fd, panel.GRAB_INPUT, 1)
                        grabbed = True
                    except OSError:
                        pass  # The patched input service routes independently of existing grabs.
                was_idle = display_is_idle()
                with pause_frontend(wake):
                    screen = gfx.Display(offscreen=True)
                    fb, position, original, paint = frame_transport(screen, panel)
                    image = wallpaper()
                    entry = Entry(settings["length"])
                    started = time.monotonic()
                    last_activity = started
                    shutdown = None
                    shutdown_started = 0.0
                    next_display_check = started
                    invalid, unlock, retry = -100.0, 0.0, 0.0
                    failures = 0
                    last_state = None
                    dirty = True
                    sources = [receiver] + ([controller.fd] if grabbed else [])
                    hat_values = {16: 0, 17: 0}
                    while True:
                        if not wake and os.getppid() != parent:
                            return
                        now = time.monotonic()
                        if shutdown is not None and shutdown.poll() is not None and now - shutdown_started >= 15:
                            # Keep the PIN gate active if the normal shutdown path failed.
                            shutdown = None
                            last_activity = now
                        if shutdown is None and lock_idle_expired(now, last_activity, unlock):
                            try:
                                shutdown = subprocess.Popen(SHUTDOWN_COMMAND, stdin=subprocess.DEVNULL,
                                                            start_new_session=True)
                                shutdown_started = now
                            except OSError as error:
                                print(f"Lock screen shutdown: {error}", file=sys.stderr)
                                last_activity = now
                        display_state = (int(time.time() // 60), now - invalid < 1.3, max(0, math.ceil(retry - now)))
                        if unlock and now - unlock >= (.05 if reduced else .25):
                            # Discard an idle/saver snapshot and let the active renderer redraw.
                            restore_active_display()
                            if wake and not was_idle:
                                os.pwrite(fb, original, position)
                            break
                        animated = not reduced and (now - entry.last < .22 or now - invalid < .36 or unlock)
                        if dirty or animated or display_state != last_state:
                            draw_lock(screen, image, entry, now, invalid, retry, unlock, reduced, style)
                            paint()
                            if not READY.exists():
                                restore_active_display()
                                READY.write_text(str(os.getpid()))
                                next_display_check = now + .5
                            last_state = display_state
                        if now >= next_display_check:
                            next_display_check = now + .5
                            if display_is_idle():
                                restore_active_display()
                                was_idle = True
                        dirty = False
                        for source in select.select(sources, [], [], .032 if animated or unlock else .25)[0]:
                            try:
                                data = receiver.recv(32) if source is receiver else os.read(source, HomeInput.event.size * 64)
                            except BlockingIOError:
                                continue
                            for _, _, kind, code, value in HomeInput.event.iter_unpack(data):
                                key = None
                                if kind == 3 and code in panel.HAT and value != hat_values[code]:
                                    hat_values[code] = value
                                    if value:
                                        key = panel.HAT[code][value > 0]
                                elif kind == 1 and value == 1:
                                    key = "edit" if code == 307 else panel.BUTTONS.get(code)
                                if not key or now < started + .24 or unlock or shutdown is not None:
                                    continue
                                last_activity = now
                                if now < retry:
                                    continue
                                dirty = True
                                if entry.handle(key):
                                    if matches(entry.code, settings):
                                        unlock = time.monotonic()
                                    else:
                                        invalid = time.monotonic()
                                        failures += 1
                                        retry = invalid + (15 if failures % 5 == 0 else .38)
                                        entry = Entry(settings["length"])
            finally:
                READY.unlink(missing_ok=True)
                CHANNEL.unlink(missing_ok=True)
                if fb is not None:
                    os.close(fb)
                if screen is not None:
                    screen.close()
                if controller.fd is not None:
                    os.close(controller.fd)


if __name__ == "__main__":
    def stop(_signal, _frame):
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    lock("--wake" in sys.argv)
