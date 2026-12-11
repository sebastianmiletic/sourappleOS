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
VOLUME = {114, 115}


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
    nodes = []
    for node in Path("/sys/class/input").glob("event*"):
        try:
            words = (node / "device/capabilities/key").read_text().split()
            mask = sum(int(word, 16) << (64 * index) for index, word in enumerate(reversed(words)))
            if any(mask & (1 << key) for key in VOLUME):
                nodes.append(os.open("/dev/input/" + node.name, os.O_RDONLY | os.O_NONBLOCK))
        except OSError:
            continue
    if not nodes:
        return
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    pressed = set()
    armed = True
    while True:
        for fd in select.select(nodes, [], [])[0]:
            for _, _, kind, key, value in EVENT.iter_unpack(os.read(fd, EVENT.size * 64)):
                if kind != 1 or key not in VOLUME:
                    continue
                if value == 0:
                    pressed.discard(key)
                    armed = not pressed
                elif value == 1:
                    pressed.add(key)
                if armed and pressed == VOLUME:
                    armed = False
                    subprocess.Popen([sys.executable, __file__, "--capture"], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, close_fds=True)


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
            d.text("Press both volume buttons to take a screenshot.", 24, 118, 17)
        first = (self.index // 9) * 9
        for i, path in enumerate(self.images[first:first + 9]):
            row, col = divmod(i, 3)
            x, y = 24 + col * 199, 73 + row * 115
            d.box(x, y, 191, 107, (110, 125, 165) if first + i == self.index else (39, 47, 65))
            d.image(path, x + 3, y + 3, 185, 101)
        d.text("A View    X Refresh    B Back", 24, 446, 15)


if __name__ == "__main__":
    if sys.argv[1:] == ["--capture"]:
        print(capture())
    else:
        monitor_buttons()
