"""Framebuffer photo capture and on-device gallery."""
import fcntl
import os
import select
import signal
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

DIRECTORY = Path("/mnt/mmc/PHOTOS")
SYSTEM = Path("/sys/class/graphics/fb0")
EVENT = struct.Struct("@llHHi")
VOLUME_NOTICE = Path("/run/sourapple-volume")
SAVER_MARKER = Path("/run/sourapple-manual-saver")
IDLE_MARKER = Path("/run/muos/is_idle")
INPUT_ACTIVITY = Path("/run/muinput/local_activity")


def wake_saver():
    if not IDLE_MARKER.exists():
        return
    try:
        fd = os.open("/run/muos/hotkey", os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(fd, b"SOUR_SAVER_WAKE\n")
        finally:
            os.close(fd)
    except OSError:
        pass

DIGITS = ("75557", "26227", "71747", "71717", "55711", "74717", "74757", "71111", "75757", "75717")


class ScreenshotChord:
    def __init__(self):
        self.pressed = {}
        self.armed = True

    def feed(self, kind, code, value):
        if kind == 0 and code == 3:  # SYN_DROPPED
            self.pressed.clear()
            self.armed = True
            return False
        if kind == 3 and code == 17:
            key, down = "up", value < 0
        elif kind == 1 and code in (307, 544) and value != 2:
            key, down = ("x" if code == 307 else "up"), bool(value)
        else:
            return False
        if not down:
            self.pressed.pop(key, None)
            if not self.pressed:
                self.armed = True
            return False
        now = time.monotonic()
        self.pressed.setdefault(key, now)
        if self.armed and len(self.pressed) == 2 and now - min(self.pressed.values()) <= .25:
            self.armed = False
            return True
        return False


def trigger_capture():
    subprocess.Popen([sys.executable, __file__, "--capture"], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True)


class VolumeIndicator:
    left, top = 464, 19
    width, height = 160, 44

    def __init__(self):
        self.last = None
        self.frame = None
        self.region = {}
        self.until = 0

    def render(self, percent, muted, bits):
        width, height = self.width, self.height
        def pixel(rgb):
            r, g, b = rgb
            return bytes((b, g, r, 255)) if bits == 32 else struct.pack(
                "<H", ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3))
        background = pixel((22, 26, 33))
        light = pixel((237, 240, 247))
        accent = pixel((175, 226, 182))
        shade = pixel((63, 73, 90))
        step = len(background)
        rows = [bytearray(background * width) for _ in range(height)]

        def box(x, y, w, h, color):
            for row in rows[y:y + h]:
                row[x * step:(x + w) * step] = color * w

        # Speaker silhouette and an X while muted.
        box(13, 13, 5, 7, light)
        for col in range(5):
            box(18 + col, 12 - col, 1, 9 + 2 * col, light)
        for index in range(6):
            box(27 + index, 13 + index, 1, 1, light)
            if muted:
                box(32 - index, 13 + index, 1, 1, light)
        for index, digit in enumerate(str(percent)):
            for y, mask in enumerate(DIGITS[int(digit)]):
                for x in range(3):
                    if int(mask) & (4 >> x):
                        box(116 + index * 8 + x * 2, 11 + y * 2, 2, 2, light)
        tail = 116 + len(str(percent)) * 8
        for x, y in ((0, 11), (5, 19), (5, 12), (4, 14), (3, 16), (2, 18)):
            box(tail + x, y, 2, 2, light)
        box(13, 30, 134, 4, shade)
        if percent and not muted:
            box(13, 30, max(1, round(percent * 1.34)), 4, accent)
        return tuple(map(bytes, rows))

    def paint(self, state=None):
        if state is None and not self.region:
            return
        try:
            stride = int((SYSTEM / "stride").read_text())
            bits = int((SYSTEM / "bits_per_pixel").read_text())
            x, y = map(int, (SYSTEM / "pan").read_text().split(","))
            if bits not in (16, 32) or (x + self.left + self.width) * (bits // 8) > stride:
                return
            fd = os.open("/dev/fb0", os.O_RDWR)
            try:
                if self.frame is None or self.frame[:2] != (state, bits):
                    self.frame = (state, bits, self.render(*state, bits) if state else ())
                old = self.region
                self.region = {}
                for row, overlay in enumerate(self.frame[2]):
                    offset = (y + self.top + row) * stride + (x + self.left) * (bits // 8)
                    current = os.pread(fd, len(overlay), offset)
                    if len(current) != len(overlay):
                        continue
                    previous = old.pop((bits, stride, offset), None)
                    # An active renderer can overwrite the indicator between frames.
                    # Preserve its newest pixels for the eventual restoration.
                    original = previous[1] if previous and current == previous[0] else current
                    if current != overlay:
                        os.pwrite(fd, overlay, offset)
                    self.region[bits, stride, offset] = (overlay, original)
                for (old_bits, old_stride, offset), (overlay, original) in old.items():
                    if old_bits == bits and old_stride == stride and os.pread(fd, len(overlay), offset) == overlay:
                        os.pwrite(fd, original, offset)
            finally:
                os.close(fd)
        except (OSError, ValueError):
            self.region.clear()

    def update(self):
        state = None
        try:
            timestamp = VOLUME_NOTICE.stat().st_mtime_ns
            if timestamp != self.last:
                self.last = timestamp
                self.until = time.monotonic() + 1.3
            if time.monotonic() < self.until:
                level, muted = map(int, VOLUME_NOTICE.read_text().split())
                state = (max(0, min(100, level)), bool(muted))
        except (OSError, ValueError):
            pass
        self.paint(state)
        return .04 if state else .12



def capture():
    stride = int((SYSTEM / "stride").read_text())
    bits = int((SYSTEM / "bits_per_pixel").read_text())
    x, y = map(int, (SYSTEM / "pan").read_text().split(","))
    step = bits // 8
    width, height = (640, 480)
    if bits not in (16, 32) or (x + width) * step > stride:
        raise RuntimeError("Unsupported framebuffer")
    fd = os.open("/dev/fb0", os.O_RDWR)
    try:
        offset = stride * y + x * step
        frame_length = (height - 1) * stride + width * step
        frame = os.pread(fd, frame_length, offset)
        if len(frame) != frame_length:
            raise RuntimeError("Incomplete framebuffer")
        if bits == 32:
            rows = []
            for row in range(height):
                line = frame[row * stride:row * stride + width * 4]
                pixels = bytearray(width * 3)
                pixels[0::3], pixels[1::3], pixels[2::3] = line[2::4], line[1::4], line[0::4]
                rows.append(b"\0" + pixels)
            def chunk(name, data):
                return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
            image = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            image += chunk(b"IDAT", zlib.compress(b"".join(rows), 3)) + chunk(b"IEND", b"")
        else:
            raw = b"".join(frame[i * stride:i * stride + 1280] for i in range(height))
            image = subprocess.run(["/usr/bin/ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format",
                                    "rgb565le", "-video_size", "640x480", "-i", "pipe:0",
                                    "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                                   input=raw, capture_output=True, check=True, timeout=10).stdout
        DIRECTORY.mkdir(exist_ok=True)
        name = time.strftime("Screenshot-%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000:06}.png"
        temporary = DIRECTORY / ("." + name)
        temporary.write_bytes(image)
        temporary.replace(DIRECTORY / name)

        # Touch only the outer edge, and restore it only while those pixels
        # still contain our flash. A live renderer may repaint them first.
        rim = []
        for row in range(height):
            spans = ((0, width),) if row < 6 or row >= height - 6 else ((0, 6), (width - 6, width))
            for start, end in spans:
                relative = row * stride + start * step
                white = b"\xff" * ((end - start) * step)
                os.pwrite(fd, white, offset + relative)
                rim.append((relative, white))
        sound = Path(__file__).with_name("shutter.wav")
        environment = dict(os.environ)
        environment.setdefault("XDG_RUNTIME_DIR", "/run")
        environment.setdefault("PIPEWIRE_RUNTIME_DIR", "/run")
        subprocess.Popen(["/usr/bin/aplay", "-q", str(sound)], env=environment,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(.08)
        for relative, white in rim:
            if os.pread(fd, len(white), offset + relative) == white:
                os.pwrite(fd, frame[relative:relative + len(white)], offset + relative)
        return DIRECTORY / name
    finally:
        os.close(fd)


def monitor_buttons():
    lock = Path("/run/sourapple-photo.lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    def controllers():
        nodes = {}
        for node in Path("/sys/class/input").glob("event*"):
            try:
                if (node / "device/name").read_text().strip() == "muOS-Keys":
                    fd = os.open("/dev/input/" + node.name, os.O_RDONLY | os.O_NONBLOCK)
                    nodes[fd] = ScreenshotChord()
            except OSError:
                continue
        return nodes

    signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    nodes = {}
    indicator = VolumeIndicator()
    while True:
        if not nodes:
            nodes = controllers()
        timeout = indicator.update()
        try:
            entered = SAVER_MARKER.stat().st_mtime_ns
            if INPUT_ACTIVITY.stat().st_mtime_ns > entered:
                wake_saver()
        except OSError:
            pass
        for fd in select.select(list(nodes), [], [], timeout)[0]:
            try:
                data = os.read(fd, EVENT.size * 64)
                if not data:
                    raise OSError("Controller disconnected")
            except OSError:
                os.close(fd)
                del nodes[fd]
                continue
            for _, _, kind, key, value in EVENT.iter_unpack(data):
                if (kind == 1 and value == 1) or (kind == 3 and key in (16, 17) and value):
                    wake_saver()
                if nodes[fd].feed(kind, key, value):
                    trigger_capture()


class Photos:
    def __init__(self, screen):
        self.screen = screen
        self.images = []
        self.index = 0
        self.full = False
        self.update()

    def update(self):
        self.images = sorted((p for p in DIRECTORY.glob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg")),
                             reverse=True)

    def animating(self):
        return False

    def handle(self, key):
        if key in ("up", "left", "down", "right") and self.images:
            step = {"up": -3, "down": 3, "left": -1, "right": 1}[key]
            self.index = (self.index + step) % len(self.images)
        if key == "edit":
            self.update()
            self.index = min(self.index, max(0, len(self.images) - 1))
        if key == "select" and self.images:
            self.full = not self.full
        if key == "back":
            if self.full:
                self.full = False
            else:
                return False
        return True

    def draw(self):
        d = self.screen
        d.box(0, 0, 640, 480, (18, 22, 32))
        if self.full:
            d.image(self.images[self.index], 0, 0, 640, 480)
            return
        d.text("Photos", 24, 22, 26)
        if not self.images:
            d.text("No screenshots yet.", 24, 118, 17)
        first = (self.index // 9) * 9
        for i, path in enumerate(self.images[first:first + 9]):
            row, col = divmod(i, 3)
            x, y = 24 + col * 199, 73 + row * 115
            d.box(x, y, 191, 107, (110, 125, 165) if first + i == self.index else (39, 47, 65))
            d.image(path, x + 3, y + 3, 185, 101)
        d.text("A View    X Refresh    Up + X Screenshot    B Back", 24, 446, 15)


if __name__ == "__main__":
    if sys.argv[1:] == ["--capture"]:
        print(capture())
    else:
        monitor_buttons()
