"""Show a controller overlay over a frozen frame, then resume the owned emulator."""

import fcntl
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time

import display as gfx
from browse import HomeInput

ROOT = Path(__file__).resolve().parent
SYSTEM = Path("/sys/class/graphics/fb0")
ART = ROOT.parent / "quick-icons"
BUTTONS = {304: "select", 305: "back", 310: "prev_tab", 311: "next_tab", 316: "home",
           544: "up", 545: "down", 546: "left", 547: "right"}
GRAB_INPUT = 0x40044590  # EVIOCGRAB on aarch64 Linux
HAT = {16: ("left", "right"), 17: ("up", "down")}
CONTROLS = (("Volume", "volume"), ("Brightness", "brightness"), ("Low power", "power"),
            ("Previous track", "music"), ("Play or pause", "music"), ("Next track", "music"))


def snapshot(path):
    """Read the current pan buffer on the RG35XX Pro's 32-bit framebuffer."""
    stride = int((SYSTEM / "stride").read_text())
    x, y = map(int, (SYSTEM / "pan").read_text().split(","))
    if stride < 2560 or (SYSTEM / "bits_per_pixel").read_text().strip() != "32":
        return
    with open("/dev/fb0", "rb", buffering=0) as fb:
        fb.seek(y * stride)
        memory = fb.read(480 * stride)
    if len(memory) != 480 * stride:
        return
    pixels = b"".join(memory[i * stride + x * 4:i * stride + x * 4 + 2560] for i in range(480))
    info = struct.pack("<IiiHHIIiiII", 40, 640, -480, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    path.write_bytes(struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54) + info + pixels)


def gauge(screen, y, icon, label, value, amount):
    screen.image(ART / (icon + ".png"), 21, y, 24, 24)
    screen.text(label, 54, y + 3, 15, max_width=86)
    screen.text(value, 197, y + 3, 15, align="right", max_width=58)
    screen.box(210, y + 10, 142, 7, (45, 50, 64))
    if amount > 0:
        screen.box(210, y + 10, int(142 * min(100, amount) / 100), 7, (149, 159, 187))


def number(path):
    value = gfx.read(path)
    return int(value) if value.isdecimal() else 0


def panel(frame, emulator):
    # Draw off-screen. A second fbcon window would switch the emulator's display mode.
    screen = gfx.Display(offscreen=True)
    pixel_format = gfx.api(gfx.SDL, "SDL_MasksToPixelFormatEnum", gfx.U, gfx.I, gfx.U, gfx.U, gfx.U, gfx.U)
    read_pixels = gfx.api(gfx.SDL, "SDL_RenderReadPixels", gfx.I, gfx.P, gfx.P, gfx.U, gfx.P, gfx.I)
    stride = int((SYSTEM / "stride").read_text())
    offset_x, offset_y = map(int, (SYSTEM / "pan").read_text().split(","))
    if stride != 2560 or offset_x or (SYSTEM / "bits_per_pixel").read_text().strip() != "32":
        raise RuntimeError("The emulator framebuffer is not in the supported 640×480 format")
    fb = os.open("/dev/fb0", os.O_RDWR)
    position = offset_y * stride
    original = os.pread(fb, stride * 480, position)
    pixels = (gfx.B * (stride * 480))()
    format_id = pixel_format(32, 0xff0000, 0x00ff00, 0x0000ff, 0)
    controller = HomeInput()
    if controller.fd is None:
        screen.close()
        os.close(fb)
        return
    try:
        fcntl.ioctl(controller.fd, GRAB_INPUT, 1)
    except OSError:
        os.close(controller.fd)
        screen.close()
        os.close(fb)
        return
    tab = selection = 0
    running = dirty = True
    job = None
    previous_cpu = gfx.cpu_sample()
    cpu = 0
    next_sample = 0
    can_close = time.monotonic() + .32
    try:
        while running:
            ready = select.select([controller.fd], [], [], .06)[0]
            data = os.read(controller.fd, controller.event.size * 32) if ready else b""
            for _, _, kind, code, value in controller.event.iter_unpack(data):
                key = None
                if kind == 1:
                    mapped = BUTTONS.get(code)
                    # Leave on release so the resumed app never sees a stray Back.
                    if value == 0 and (mapped == "back" or (mapped == "select" and tab == 2)
                                       or (mapped == "home" and time.monotonic() > can_close)):
                        running = False
                        break
                    if value == 1:
                        key = mapped
                elif kind == 3 and code in HAT and value:
                    key = HAT[code][value > 0]
                if key in ("prev_tab", "next_tab"):
                    tab = (tab + (1 if key == "next_tab" else -1)) % 3
                elif key in ("up", "down") and tab == 1:
                    selection = (selection + (-1 if key == "up" else 1)) % len(CONTROLS)
                elif key in ("select", "left", "right") and tab == 1 and (job is None or job.poll() is not None):
                    action = (
                        {"left": "volume-down", "right": "volume-up", "select": "mute"},
                        {"left": "brightness-down", "right": "brightness-up"},
                        {"select": "power"}, {"select": "previous"}, {"select": "music"}, {"select": "next"},
                    )[selection].get(key)
                    if action:
                        job = subprocess.Popen(["/bin/sh", str(ROOT / "wave-controls.sh"), action])
                dirty |= bool(key)
            now = time.monotonic()
            if now >= next_sample:
                total, idle = gfx.cpu_sample()
                cpu = (100 * (1 - (idle - previous_cpu[1]) / (total - previous_cpu[0]))
                       if total > previous_cpu[0] else 0)
                previous_cpu = (total, idle)
                next_sample = now + 1
                dirty = True
            if dirty:
                screen.box(0, 0, 640, 480, (15, 19, 28))
                if frame.exists():
                    screen.image(frame, 0, 0, 640, 480)
                screen.box(0, 0, 376, 480, (17, 20, 29))
                screen.box(0, 0, 376, 480, (52, 57, 73), frame=True)
                battery = gfx.battery() or 0
                for i, (label, icon) in enumerate((("Home", "home"), ("Settings", "settings"), ("Game", "fps"))):
                    x = 19 + i * 56
                    if i == tab:
                        screen.box(x, 12, 48, 33, (49, 57, 77))
                    screen.image(ART / (icon + ".png"), x + 12, 16, 24, 24)
                screen.text(time.strftime("%H:%M"), 216, 19, 17)
                screen.text(f"{battery}%", 352, 19, 17, align="right")
                for y in (54, 433):
                    screen.draw_line(20, y, 355, y, (66, 70, 88))
                if tab == 0:
                    ram, total = gfx.memory()
                    wifi = gfx.read("/sys/class/net/wlan0/operstate") == "up"
                    bluetooth = gfx.read("/run/muos/bluetooth_state") == "ready"
                    for i, (icon, title, value, amount) in enumerate((
                        ("wifi", "Wi-Fi", "Online" if wifi else "Offline", wifi * 100),
                        ("bluetooth", "Bluetooth", "Ready" if bluetooth else "Off", bluetooth * 100),
                        ("battery", "Battery", f"{battery}%", battery),
                        ("cpu", "CPU", f"{cpu:.0f}%", cpu),
                        ("ram", "RAM", f"{ram * 100 // total if total else 0}%", ram * 100 / total if total else 0),
                    )):
                        gauge(screen, 70 + i * 47, icon, title, value, amount)
                    screen.draw_line(20, 316, 355, 316, (66, 70, 88))
                    screen.image(ART / "music.png", 20, 340, 32, 32)
                    screen.text(gfx.read("/run/waveos-now-playing", "No tracks"), 69, 347, 17, max_width=280)
                elif tab == 1:
                    for i, (label, icon) in enumerate(CONTROLS):
                        y = 69 + i * 55
                        if i == selection:
                            screen.box(18, y, 337, 43, (48, 56, 75))
                        screen.image(ART / (icon + ".png"), 28, y + 10, 25, 25)
                        screen.text(label, 64, y + 10, 17)
                        if i < 2:
                            percent = number("/opt/muos/config/settings/general/" + ("volume" if i == 0 else "brightness"))
                            maximum = number("/opt/muos/device/config/screen/bright")
                            if i == 1 and maximum:
                                percent = percent * 100 // maximum
                            screen.text(f"{percent}%", 340, y + 10, 17, align="right")
                else:
                    screen.text(emulator, 22, 83, 26)
                    screen.box(19, 138, 337, 44, (49, 57, 77))
                    screen.text("Resume game", 34, 150, 20)
                screen.text("L/R Tabs     A Select     B Resume", 22, 449, 15)
                if read_pixels(screen.renderer, None, format_id, pixels, stride) != 0:
                    raise RuntimeError(gfx.error())
                os.pwrite(fb, pixels, position)
                dirty = False
    finally:
        try:
            os.pwrite(fb, original, position)
        finally:
            os.close(fb)
        os.close(controller.fd)
        screen.close()


def monitor(emulator, argv):
    # The native content loader and its emulator-specific launch scripts can be nested.
    # Let the outer launch own the controller gesture exactly once.
    if os.environ.get("SOURAPPLE_PANEL_OWNER"):
        return subprocess.call(argv)
    environment = dict(os.environ, SOURAPPLE_PANEL_OWNER="1")
    child = subprocess.Popen(argv, env=environment, process_group=0)

    def group_signal(sig):
        try:
            os.killpg(child.pid, sig)
        except ProcessLookupError:
            pass
    keys = HomeInput()
    last_press = None

    class Gesture:
        def handle(self, key):
            nonlocal last_press
            now = time.monotonic()
            if last_press is None or now - last_press > .55:
                last_press = now
                return
            last_press = None
            if child.poll() is not None:
                return
            if emulator == "muOS menu" and gfx.read(Path(f"/proc/{child.pid}/comm")) in {
                "muxlaunch", "muxpass", "muxpasscfg", "muxnetprofile", "muxnetproxy", "muxwebcode"
            }:
                return
            # Check before freezing so an unsupported video mode cannot stall play.
            if gfx.read(SYSTEM / "bits_per_pixel") != "32" or gfx.read(SYSTEM / "stride") != "2560":
                return
            with tempfile.TemporaryDirectory(prefix="sourapple-panel-") as temp:
                frame = Path(temp) / "screen.bmp"
                try:
                    group_signal(signal.SIGSTOP)
                    snapshot(frame)
                    environment = os.environ.copy()
                    environment.pop("LD_LIBRARY_PATH", None)
                    environment.pop("LD_PRELOAD", None)
                    with open("/tmp/sourapple-game-panel.log", "a") as log:
                        subprocess.run([sys.executable, __file__, "--panel", str(frame), emulator],
                                       env=environment, stderr=log, check=False)
                except OSError as error:
                    print(f"Game overlay unavailable: {error}", file=sys.stderr)
                finally:
                    group_signal(signal.SIGCONT)

    gesture = Gesture()
    try:
        while child.poll() is None:
            if keys.fd is not None:
                if select.select([keys.fd], [], [], .35)[0]:
                    keys.check(gesture)
            else:
                return child.wait()
    except KeyboardInterrupt:
        group_signal(signal.SIGTERM)
        return child.wait()
    finally:
        if keys.fd is not None:
            os.close(keys.fd)
    return child.returncode


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda _sig, _frame: signal.raise_signal(signal.SIGINT))
    if sys.argv[1] == "--panel":
        panel(Path(sys.argv[2]), sys.argv[3])
    else:
        sys.exit(monitor(sys.argv[1], sys.argv[2:]))
