"""Show a controller overlay over a frozen frame, then resume the owned emulator."""

import fcntl
import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import stat
import struct
import sys
import time

import display as gfx
from connectivity import read_rows
from game_audio import isolate_game_audio

ROOT = Path(__file__).resolve().parent
SYSTEM = Path("/sys/class/graphics/fb0")
PICKLES = Path("/run/muos/pickles")
ART = ROOT.parent / "quick-icons"
GAME_HOME = Path("/run/sourapple-game-home.sock")
NATIVE_MENU = Path("/run/sourapple-native-menu")
PSP_RETURN_HOME = Path("/run/sourapple-psp-return-home")
PSP_KEYS = {"psp-save": 60, "psp-load": 61, "psp-slot": 62}
QUIT_ACTIONS = {"quit", "drastic-quit", "psp-quit", "exit-game", "exit"}


def keyboard():
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, 0x40045564, 1)  # UI_SET_EVBIT, EV_KEY
        for key in range(1, 89):
            fcntl.ioctl(fd, 0x40045565, key)  # UI_SET_KEYBIT
        os.write(fd, struct.pack("@80sHHHHI1024x", b"SourApple Emulator Controls", 3, 0, 0, 1, 0))
        fcntl.ioctl(fd, 0x5501)  # UI_DEV_CREATE
        return fd
    except OSError:
        os.close(fd)
        raise


def keyboard_press(fd, key):
    for value in (1, 0):
        os.write(fd, struct.pack("@llHHi", 0, 0, 1, key, value)
                 + struct.pack("@llHHi", 0, 0, 0, 0, 0))
        time.sleep(.08)


def open_native(*keys):
    NATIVE_MENU.touch()
    try:
        send_buttons(*keys)
    finally:
        NATIVE_MENU.unlink(missing_ok=True)


BUTTONS = {304: "select", 305: "back", 310: "prev_tab", 311: "next_tab", 316: "home",
           544: "up", 545: "down", 546: "left", 547: "right"}
GRAB_INPUT = 0x40044590  # EVIOCGRAB on aarch64 Linux
HAT = {16: ("left", "right"), 17: ("up", "down")}
CONTROLS = (
    ("volume", {"left": "volume-down", "right": "volume-up"}),
    ("brightness", {"left": "brightness-down", "right": "brightness-up"}),
    ("power", {"select": "power"}),
    ("music", {}),
    ("wifi", {}),
    ("bluetooth", {}),
)
TRANSPORT = ("previous", "music", "next")
INK = (17, 20, 29)
EDGE = (47, 53, 70)
FOCUS = (48, 56, 77)
SLATE = (153, 161, 186)


def rounded(screen, x, y, width, height, radius, tint):
    screen.box(x + radius, y, width - radius * 2, height, tint)
    for row in range(radius):
        inset = radius - int((radius ** 2 - (radius - row - .5) ** 2) ** .5)
        screen.draw_line(x + inset, y + row, x + width - inset - 1, y + row, tint)
        bottom = y + height - row - 1
        screen.draw_line(x + inset, bottom, x + width - inset - 1, bottom, tint)
    screen.box(x, y + radius, width, height - radius * 2, tint)


def bar(screen, x, y, width, amount):
    rounded(screen, x, y, width, 6, 3, EDGE)
    length = max(0, min(width, round(width * amount / 100)))
    if length:
        rounded(screen, x, y, length, 6, min(3, length // 2), SLATE)


def icon(screen, name, x, y, size=22):
    screen.image(ART / f"{name}.png", x, y, size, size)


def quick_input(selection, focus, key):
    if selection == 3:
        if key in ("left", "right"):
            focus = max(0, min(2, focus + (1 if key == "right" else -1)))
        return focus, TRANSPORT[focus] if key == "select" else None
    return focus, CONTROLS[selection][1].get(key)


class ConnectivityPicker:
    def __init__(self, audio_group=None):
        self.kind = None
        self.selected = 0
        self.job = None
        self.audio_group = audio_group

    def rows(self):
        return [row for row in read_rows(self.kind) if row[0] != "settings"]

    def run(self, action, *arguments):
        if self.job is None or self.job.poll() is not None:
            if self.kind == "volume":
                arguments = (arguments[0] if arguments else "", str(self.audio_group or ""))
            self.job = subprocess.Popen([sys.executable, str(ROOT / "connectivity.py"),
                                         action, self.kind, *arguments])

    def open(self, selection):
        self.kind = CONTROLS[selection][0]
        self.selected = 0
        self.run("list")

    def handle(self, key):
        rows = self.rows()
        if key == "back":
            self.kind = None
        elif rows:
            self.selected = min(self.selected, len(rows) - 1)
            if key in ("up", "down"):
                self.selected = (self.selected + (1 if key == "down" else -1)) % len(rows)
            elif self.kind == "volume":
                if key in ("left", "right"):
                    self.run(key, rows[self.selected][0])
            elif key == "select":
                self.run("select", rows[self.selected][0])

    def draw(self, screen):
        if not self.kind:
            return
        rounded(screen, 16, 65, 340, 358, 12, (25, 30, 43))
        icon(screen, self.kind, 30, 75)
        screen.text({"wifi": "Wi-Fi networks", "bluetooth": "Bluetooth devices",
                     "volume": "Volume mixer"}[self.kind], 63, 77, 17)
        rows = self.rows()
        if not rows:
            busy = self.job and self.job.poll() is None
            empty = {"wifi": "No saved Wi-Fi networks", "bluetooth": "No paired devices",
                     "volume": "Volume levels unavailable"}[self.kind]
            screen.text("Checking…" if busy else empty, 38, 122, 16)
        start = max(0, min(self.selected - 4, len(rows) - 6))
        for index, (_, title, status) in enumerate(rows[start:start + 6], start):
            y = 112 + (index - start) * 49
            if index == self.selected:
                rounded(screen, 26, y, 320, 46, 7, FOCUS)
            screen.text(title, 36, y + 2, 16, max_width=298)
            if self.kind == "volume" and status.endswith("%"):
                bar(screen, 36, y + 29, 228, int(status[:-1]))
                screen.text(status, 328, y + 13, 14, SLATE, align="right")
            else:
                screen.text(status, 36, y + 23, 14, SLATE)
        screen.box(18, 443, 340, 32, INK)
        hint = "Left / Right Adjust    B Back" if self.kind == "volume" else "D-pad Navigate    A Select    B Back"
        screen.text(hint, 22, 449, 15)


def draw_quick(screen, selection, cpu, music_focus):
    for i, (symbol, file, fallback) in enumerate((
        ("wifi", "wifi", "Offline"), ("bluetooth", "bluetooth", "Bluetooth"),
    )):
        y = 62 + i * 39
        if selection == i + 4:
            rounded(screen, 18, y, 340, 33, 7, FOCUS)
        icon(screen, symbol, 26, y + 5)
        screen.text(gfx.read(f"/run/sourapple-quick/{file}") or fallback, 57, y + 5, 17, max_width=269)
        screen.text("›", 337, y + 4, 18, SLATE)
    ram, total = gfx.memory()
    gpu = number("/sys/class/devfreq/gpu/load")
    temp = gfx.temperatures()
    for i, (symbol, label, amount, heat) in enumerate((
        ("cpu", "CPU", cpu, temp.get("cpu_thermal_zone", "")),
        ("gpu", "GPU", gpu, temp.get("gpu_thermal_zone", "")),
        ("ram", "RAM", ram * 100 // max(1, total), ""),
    )):
        x = 23 + i * 112
        icon(screen, symbol, x, 147, 19)
        screen.text(label, x + 24, 145, 16)
        screen.text(f"{amount:.0f}% · {heat}" if heat else f"{amount:.0f}%", x, 170, 15, max_width=101)
        bar(screen, x, 194, 96, amount)
    screen.draw_line(20, 208, 354, 208, EDGE)
    volume = number("/opt/muos/config/settings/general/volume")
    brightness = number("/opt/muos/config/settings/general/brightness")
    maximum = number("/opt/muos/device/config/screen/bright")
    low = Path("/run/waveos-power-cap").is_file()
    for i, (symbol, label, amount) in enumerate((
        ("volume", "Volume", volume), ("brightness", "Brightness", brightness * 100 // max(1, maximum)),
        ("power", "Low power", None),
    )):
        y = 216 + i * 39
        if i == selection:
            rounded(screen, 18, y, 340, 34, 7, FOCUS)
        icon(screen, symbol, 26, y + 6)
        screen.text(label, 57, y + 7, 15)
        screen.text(f"{amount}%" if amount is not None else ("On" if low else "Off"),
                    345, y + 7, 15, align="right")
        if amount is not None:
            bar(screen, 182, y + 14, 102, amount)
    screen.draw_line(20, 336, 354, 336, EDGE)
    if selection == 3:
        rounded(screen, 18, 344, 340, 81, 8, FOCUS)
    rounded(screen, 24, 350, 34, 34, 7, EDGE)
    icon(screen, "music", 30, 356, 22)
    lines = gfx.read("/run/waveos-now-playing", "No tracks").splitlines()
    track = lines[0] if lines else "No tracks"
    try:
        elapsed, duration, playing = map(int, lines[1].split())
    except (IndexError, ValueError):
        elapsed = duration = playing = 0
    screen.text(track, 66, 354, 17, max_width=151)
    for index, symbol in enumerate(("previous", "pause" if playing else "play", "next")):
        x = 224 + index * 41
        if selection == 3 and index == music_focus:
            rounded(screen, x, 349, 32, 32, 7, (103, 113, 143))
        icon(screen, symbol, x + 5, 354, 22)
    bar(screen, 66, 392, 276, elapsed * 100 / duration if duration > 0 else 0)
    screen.text(f"{elapsed // 60}:{elapsed % 60:02}", 66, 401, 13)
    screen.text(f"{duration // 60}:{duration % 60:02}", 342, 401, 13, align="right")


GAME_ICONS = {
    "": "play",
    "quicksave": "save",
    "psp-save": "save",
    "quickload": "load",
    "psp-load": "load",
    "psp-slot": "slots",
    "game-settings": "settings",
}


def draw_game(screen, label, options, selection, metadata):
    fps = metadata.get("fps")
    screen.text(metadata.get("name") or label, 22, 67, 21, max_width=229 if fps else 329)
    if fps:
        screen.text(f"{fps:.1f} FPS", 351, 73, 14, SLATE, align="right")
    for index, (title, action) in enumerate(options):
        y = 106 + index * 53
        focused = index == selection
        if focused:
            rounded(screen, 18, y, 340, 46, 8, (112, 126, 163))
            rounded(screen, 19, y + 1, 338, 44, 7, FOCUS)
        else:
            rounded(screen, 18, y, 340, 46, 8, (25, 30, 44))
        rounded(screen, 26, y + 7, 32, 32, 6, (65, 77, 106) if focused else EDGE)
        icon(screen, GAME_ICONS.get(action, "exit"), 32, y + 13, 20)
        screen.text(title, 69, y + 11, 16, max_width=245)
        if focused:
            rounded(screen, 321, y + 12, 23, 22, 8, (70, 83, 113))
            screen.text("A", 332, y + 13, 14, align="center")


class VpnTab:
    def __init__(self):
        self.focus = 0
        self.job = None

    def run(self, action):
        if self.job is None or self.job.poll() is not None:
            self.job = subprocess.Popen([sys.executable, str(ROOT / "clamidia_client.py"), "quick-" + action],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def handle(self, key):
        if key in ("up", "down"):
            self.focus = 1 - self.focus
        elif key == "select":
            self.run(("toggle", "check")[self.focus])

    def draw(self, screen):
        fields = gfx.read("/run/sourapple-clamidia/quick.txt").splitlines()
        state, toggle, detail = fields if len(fields) == 3 else ("Checking…", "Connect", "")
        screen.text("Clamidia VPN", 22, 69, 24)
        screen.text(state, 22, 109, 17, (153, 210, 185) if state == "Connected" else SLATE)
        for index, label in enumerate((toggle, "Check connection")):
            y = 153 + index * 53
            rounded(screen, 18, y, 340, 44, 8, FOCUS if index == self.focus else EDGE)
            screen.text(label, 34, y + 10, 17)
            if index == self.focus:
                screen.text("A", 336, y + 10, 16, align="right")
        from textwrap import wrap
        for index, line in enumerate(wrap(detail, 41)[:4]):
            screen.text(line, 22, 273 + 22 * index, 15, SLATE, max_width=329)


def draw_panel(screen, tab, selection, cpu, label, options=(), game_selection=0, metadata=None, music_focus=1,
               picker=None, quit_focus=None, vpn=None):
    rounded(screen, 0, 0, 376, 480, 12, INK)
    symbols = (("settings", "fps", "vpn") if options else ("settings", "vpn")) if vpn else (
        ("settings", "fps") if options else ("settings",))
    for index, symbol in enumerate(symbols):
        x = 19 + index * 56
        if index == tab or (symbol == "vpn" and tab == 2):
            rounded(screen, x, 12, 48, 34, 7, FOCUS)
        icon(screen, symbol, x + 12, 17, 24)
    screen.text(time.strftime("%H:%M"), 216, 19, 17)
    charging = gfx.charging()
    icon(screen, "battery-charge" if charging else "battery", 286, 17, 22)
    battery = gfx.battery()
    screen.text(f"{battery}%" if battery is not None else "—", 352, 19, 17,
                (94, 222, 151) if charging else (234, 233, 235), align="right")
    screen.draw_line(20, 54, 355, 54, EDGE)
    screen.draw_line(20, 433, 355, 433, EDGE)
    hint = "L/R Tabs     A Select     B Back" if options or vpn else "D-pad Adjust     A Select     B Back"
    if quit_focus is not None:
        title, action = options[game_selection]
        app_exit = action == "exit"
        top = 191 if app_exit else 177
        rounded(screen, 18, top, 340, 99 if app_exit else 126, 10, (25, 30, 44))
        icon(screen, "exit", 31, top + 13, 21)
        screen.text(f"{title}?", 62, top + 11, 20)
        if not app_exit:
            screen.text("Unsaved progress will be lost.", 32, top + 43, 15, SLATE)
        choices = (title, "Cancel") if app_exit else ("Cancel", title)
        y = top + (49 if app_exit else 76)
        for index, choice in enumerate(choices):
            x = 30 + index * 162
            focused = quit_focus == index
            rounded(screen, x, y, 154, 36, 7, FOCUS if focused else INK)
            screen.text(choice, x + 77, y + 7, 16, align="center")
        hint = "Left / Right Choose     A Select     B Cancel"
    elif tab == 0:
        draw_quick(screen, selection, cpu, music_focus)
        if selection == 0:
            hint = "Left / Right Adjust    A Mixer    B Back"
        elif selection == 3:
            hint = "Left / Right Choose    A Select    B Back"
    elif tab == 2 and vpn:
        vpn.draw(screen)
    else:
        draw_game(screen, label, options, game_selection, metadata or {})
    screen.text(hint, 22, 449, 15)
    if picker:
        picker.draw(screen)

def number(path):
    value = gfx.read(path)
    return int(value) if value.isdecimal() else 0


def pickles_state():
    try:
        state = json.loads((PICKLES / "now.json").read_text())
        if not stat.S_ISFIFO((PICKLES / "control").stat().st_mode) or time.time() - state["updated"] > 5:
            return {}
        return state
    except (OSError, KeyError, TypeError, ValueError):
        return {}


def pickles_command(command):
    fd = os.open(PICKLES / "control", os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        os.write(fd, f"{command}\n".encode())
    finally:
        os.close(fd)


def send_buttons(*keys):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as controller:
        pressed = []
        try:
            for key in keys:
                controller.sendto(f"{key} 1".encode(), "/run/muinput/remote.sock")
                pressed.append(key)
                time.sleep(.09)
        finally:
            for key in reversed(pressed):
                controller.sendto(f"{key} 0".encode(), "/run/muinput/remote.sock")
                time.sleep(.09)


def close_pickles_menu():
    # Pickles may see the first Home tap before the overlay has the controller.
    send_buttons("b")
    for _ in range(8):
        if pickles_state().get("menu") == 0:
            return True
        time.sleep(.06)
    return False


def framebuffer_mode():
    try:
        stride = int((SYSTEM / "stride").read_text())
        bits = int((SYSTEM / "bits_per_pixel").read_text())
        x, y = map(int, (SYSTEM / "pan").read_text().split(","))
        if x == 0 and (bits, stride) in ((16, 1280), (32, 2560)):
            return bits, stride, y
    except (OSError, ValueError):
        pass
    return None


def panel(emulator, restore_play, session, route_fd=None, psp_keys=False, audio_group=None):
    from browse import HomeInput

    # Draw off-screen. A second fbcon window would switch the emulator's display mode.
    screen = gfx.Display(offscreen=True)
    pixel_format = gfx.api(gfx.SDL, "SDL_MasksToPixelFormatEnum", gfx.U, gfx.I, gfx.U, gfx.U, gfx.U, gfx.U)
    read_pixels = gfx.api(gfx.SDL, "SDL_RenderReadPixels", gfx.I, gfx.P, gfx.P, gfx.U, gfx.P, gfx.I)
    mode = framebuffer_mode()
    if mode is None:
        screen.close()
        return
    bits, stride, offset_y = mode
    pixel_bytes = bits // 8
    fb = os.open("/dev/fb0", os.O_RDWR)
    position = offset_y * stride
    original = os.pread(fb, stride * 480, position)
    if len(original) != stride * 480:
        os.close(fb)
        screen.close()
        return
    pixels = (gfx.B * (stride * 480))()
    masks = (0xff0000, 0x00ff00, 0x0000ff) if bits == 32 else (0xf800, 0x07e0, 0x001f)
    format_id = pixel_format(bits, *masks, 0)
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
    metadata = pickles_state() if emulator == "Game" or emulator == "Pickles" else {}
    options = [] if emulator in ("muOS menu", "Wi-Fi settings") else [("Continue", "")]
    if metadata:
        if metadata.get("saves"):
            options.append(("Save state", "quicksave"))
            if metadata.get("quicksave"):
                options.append(("Load quick save", "quickload"))
        options.extend((("Save slots & emulator settings", "game-settings"), ("Quit game", "quit")))
    elif session == "drastic":
        options.extend((("Emulator settings & save states", "game-settings"), ("Quit game", "drastic-quit")))
    elif session == "ppsspp":
        if psp_keys:
            options.extend((("Save state", "psp-save"), ("Load state", "psp-load"),
                            ("Next save slot", "psp-slot")))
        options.append(("Emulator settings", "game-settings"))
        options.append(("Quit game", "psp-quit"))
    elif session == "game":
        options.extend((("Emulator settings & saves", "game-settings"), ("Quit game", "exit-game")))
    elif session == "app" and options:
        if emulator == "Mustard Terminal":
            options.append(("Terminal settings", "terminal-settings"))
        options.append(("Quit app", "exit"))
    label = {"ppsspp": "PPSSPP", "drastic": "Nintendo DS"}.get(session, emulator)
    tab = selection = game_selection = 0
    vpn = VpnTab()
    tabs = (0, 1, 2) if options else (0, 2)
    quit_focus = None
    music_focus = 1
    picker = ConnectivityPicker(audio_group)
    from photos import ScreenshotChord, trigger_capture
    screenshot = ScreenshotChord()
    running = dirty = True
    job = network_job = None
    network_refresh = 0
    previous_cpu = gfx.cpu_sample()
    cpu = 0
    next_sample = 0
    can_close = time.monotonic() + .32
    home_exits = emulator in ("Game", "Nintendo DS", "PPSSPP", "Pickles")
    route = socket.socket(fileno=route_fd) if route_fd is not None else None
    inputs = [controller.fd] + ([route] if route else [])
    last_home = 0
    try:
        while running:
            ready = select.select(inputs, [], [], .06)[0]
            if route in ready and route.recv(1) == b"0":
                now = time.monotonic()
                if now > can_close:
                    if last_home and now - last_home <= .55:
                        break
                    last_home = now
            data = os.read(controller.fd, controller.event.size * 32) if controller.fd in ready else b""
            for _, _, kind, code, value in controller.event.iter_unpack(data):
                if screenshot.feed(kind, code, value):
                    trigger_capture()
                key = None
                if kind == 1:
                    mapped = BUTTONS.get(code)
                    if mapped == "back" and picker.kind:
                        if value == 0:
                            picker.handle("back")
                            dirty = True
                        continue
                    # Leave on release so the resumed app never sees a stray Back.
                    if value == 0:
                        if mapped == "home" and time.monotonic() > can_close:
                            now = time.monotonic()
                            if last_home and now - last_home <= .55:
                                running = False
                                break
                            last_home = now
                            continue
                        if quit_focus is not None and mapped in ("back", "select"):
                            chosen_action = options[game_selection][1]
                            if mapped == "select" and quit_focus == (0 if chosen_action == "exit" else 1):
                                return options[game_selection][1]
                            quit_focus = None
                            dirty = True
                            continue
                        if mapped == "select" and tab == 1:
                            action = options[game_selection][1]
                            if action in QUIT_ACTIONS:
                                quit_focus = 0
                                dirty = True
                                continue
                            return action
                        if mapped == "back":
                            running = False
                            break
                    if value == 1:
                        key = mapped
                elif kind == 3 and code in HAT and value:
                    key = HAT[code][value > 0]
                if picker.kind:
                    if key:
                        picker.handle(key)
                elif quit_focus is not None:
                    if key in ("up", "left"):
                        quit_focus = 0
                    elif key in ("down", "right"):
                        quit_focus = 1
                elif key in ("prev_tab", "next_tab"):
                    tab = tabs[(tabs.index(tab) + (1 if key == "next_tab" else -1)) % len(tabs)]
                    if tab == 2:
                        vpn.run("status")
                elif tab == 2 and key in ("up", "down", "select"):
                    vpn.handle(key)
                elif key in ("up", "down") and tab == 1:
                    game_selection = (game_selection + (-1 if key == "up" else 1)) % len(options)
                elif key in ("up", "down") and tab == 0:
                    selection = (selection + (-1 if key == "up" else 1)) % len(CONTROLS)
                elif key == "select" and tab == 0 and (selection == 0 or selection >= 4):
                    picker.open(selection)
                elif key in ("select", "left", "right") and tab == 0:
                    music_focus, action = quick_input(selection, music_focus, key)
                    if action and (job is None or job.poll() is not None):
                        job = subprocess.Popen(["/bin/sh", str(ROOT / "wave-controls.sh"), action])
                dirty |= bool(key)
            now = time.monotonic()
            if home_exits and last_home and now - last_home > .55:
                return "home-exit"
            if now >= network_refresh and (network_job is None or network_job.poll() is not None):
                network_job = subprocess.Popen(["/bin/sh", str(ROOT / "quick-status.sh")])
                network_refresh = now + 4
            if now >= next_sample:
                total, idle = gfx.cpu_sample()
                cpu = (100 * (1 - (idle - previous_cpu[1]) / (total - previous_cpu[0]))
                       if total > previous_cpu[0] else 0)
                previous_cpu = (total, idle)
                next_sample = now + 1
                dirty = True
            if dirty:
                draw_panel(screen, tab, selection, cpu, label, options, game_selection, metadata, music_focus, picker,
                           quit_focus, vpn)
                if read_pixels(screen.renderer, None, format_id, pixels, stride) != 0:
                    raise RuntimeError(gfx.error())
                # Composite just the panel. Keep the original app visible elsewhere.
                composed = bytearray(original)
                rendered = memoryview(pixels).cast("B")
                for y in range(480):
                    edge = min(y, 479 - y, 12)
                    inset = 12 - int((144 - (12 - edge) ** 2) ** .5)
                    start = y * stride
                    left = start + inset * pixel_bytes
                    right = start + (376 - inset) * pixel_bytes
                    composed[left:right] = rendered[left:right]
                os.pwrite(fb, composed, position)
                dirty = False
    finally:
        try:
            os.pwrite(fb, original, position)
        finally:
            os.close(fb)
        os.close(controller.fd)
        screen.close()


def inspect_session(group, emulator):
    if emulator not in ("Game", "Nintendo DS", "PPSSPP", "Pickles"):
        return "app", None
    for process in Path("/proc").glob("[0-9]*"):
        record = gfx.read(process / "stat")
        end = record.rfind(")")
        if end < 0:
            continue
        fields = record[end + 1:].split()
        if len(fields) < 3 or fields[2] != str(group):
            continue
        name = record[record.find("(") + 1:end]
        if name == "drastic":
            return "drastic", int(process.name)
        if name == "PPSSPP":
            return "ppsspp", int(process.name)
    return "game", None


def quit_psp(pid, group, keyboard_fd):
    try:
        if os.getpgid(pid) != group:
            return
        status = Path(f"/proc/{pid}/status").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return
    caught = next((int(line.split()[1], 16) for line in status.splitlines()
                   if line.startswith("SigCgt:")), 0)
    if caught & (1 << (signal.SIGTERM - 1)):
        # SDL converts this signal to SDL_QUIT and PPSSPP runs NativeShutdown.
        os.kill(pid, signal.SIGTERM)
    elif keyboard_fd is not None:
        keyboard_press(keyboard_fd, 88)  # F12, the PPSSPP Exit App binding
    else:
        return
    PSP_RETURN_HOME.touch()


def monitor(emulator, argv):
    from browse import HomeInput

    # The native content loader and its emulator-specific launch scripts can be nested.
    # Let the outer launch own the controller gesture exactly once.
    if os.environ.get("SOURAPPLE_PANEL_OWNER"):
        return subprocess.call(argv)
    environment = dict(os.environ, SOURAPPLE_PANEL_OWNER="1")
    owner = os.getppid()
    game = emulator in ("Game", "Nintendo DS", "PPSSPP", "Pickles")
    terminal = emulator == "Mustard Terminal" and Path(argv[0]).name == "sourapple-muxterm"
    home_route = None
    psp_keyboard = None
    if game:
        NATIVE_MENU.unlink(missing_ok=True)
        home_route = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
        GAME_HOME.unlink(missing_ok=True)
        home_route.bind(str(GAME_HOME))
        try:
            psp_keyboard = keyboard()
        except OSError as error:
            print(f"PSP shortcuts unavailable: {error}", file=sys.stderr)
    try:
        child = subprocess.Popen(argv, env=environment, process_group=0)
    except OSError:
        if home_route:
            home_route.close()
            GAME_HOME.unlink(missing_ok=True)
        if psp_keyboard is not None:
            os.close(psp_keyboard)
        raise

    def stop_group():
        group_signal(signal.SIGCONT)
        group_signal(signal.SIGTERM)
        try:
            return child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            group_signal(signal.SIGKILL)
            return child.wait()

    def group_signal(sig):
        try:
            os.killpg(child.pid, sig)
        except ProcessLookupError:
            pass

    def return_home(session, pid):
        if session == "ppsspp":
            quit_psp(pid, child.pid, psp_keyboard)
        elif session == "drastic":
            PSP_RETURN_HOME.touch()
            open_native("menu", "start")
        elif game and pickles_state():
            PSP_RETURN_HOME.touch()
            pickles_command("quit")
        else:
            if game:
                PSP_RETURN_HOME.touch()
            group_signal(signal.SIGTERM)
    keys = HomeInput()
    home_down = False
    last_press = None
    pickles = {}
    was_playing = False
    next_sample = 0

    class Gesture:
        def handle(self, key):
            nonlocal last_press, was_playing
            now = time.monotonic()
            if last_press is None or now - last_press > .55:
                last_press = now
                was_playing = pickles.get("menu") == 0
                return
            last_press = None
            if child.poll() is not None:
                return
            if emulator == "muOS menu" and gfx.read(Path(f"/proc/{child.pid}/comm")) in {
                "muxlaunch", "muxpass", "muxpasscfg", "muxnetprofile", "muxnetproxy", "muxwebcode"
            }:
                return
            # Check before freezing so an unsupported video mode cannot stall play.
            if framebuffer_mode() is None:
                return
            result = None
            session, emulator_pid = inspect_session(child.pid, emulator)
            with isolate_game_audio(child.pid):
                try:
                    group_signal(signal.SIGSTOP)
                    environment = os.environ.copy()
                    environment.pop("LD_LIBRARY_PATH", None)
                    environment.pop("LD_PRELOAD", None)
                    with open("/tmp/sourapple-game-panel.log", "a") as log:
                        route_fd = home_route.fileno() if home_route else -1
                        result = subprocess.run(
                            [sys.executable, __file__, "--panel", emulator, str(int(was_playing)), session,
                             str(route_fd), str(int(psp_keyboard is not None)), str(child.pid if game else 0)],
                            env=environment, stderr=log, check=False,
                            pass_fds=(route_fd,) if route_fd >= 0 else ())
                except OSError as error:
                    print(f"Game overlay unavailable: {error}", file=sys.stderr)
                finally:
                    group_signal(signal.SIGCONT)
            if result is None:
                return
            action = PANEL_COMMANDS.get(result.returncode)
            try:
                if was_playing and action not in ("quit", "game-settings") and pickles_state().get("menu"):
                    if not close_pickles_menu():
                        return
                if action == "home-exit":
                    return_home(session, emulator_pid)
                elif action == "drastic-quit":
                    open_native("menu", "start")
                elif action == "game-settings":
                    if not pickles_state().get("menu"):
                        open_native("menu")
                elif action == "psp-quit":
                    quit_psp(emulator_pid, child.pid, psp_keyboard)
                elif action == "terminal-settings" and terminal:
                    child.send_signal(signal.SIGUSR1)
                elif action in PSP_KEYS and psp_keyboard is not None:
                    keyboard_press(psp_keyboard, PSP_KEYS[action])
                elif action == "exit-game":
                    group_signal(signal.SIGTERM)
                elif action == "exit":
                    stop_group()
                elif action in ("quicksave", "quickload", "quit"):
                    pickles_command(action)
            except OSError as error:
                print(f"Pickles action unavailable: {error}", file=sys.stderr)

    gesture = Gesture()
    try:
        while child.poll() is None:
            if owner != 1 and os.getppid() != owner:
                return stop_group()
            inputs = ([keys.fd] if keys.fd is not None else []) + ([home_route] if home_route else [])
            if inputs:
                now = time.monotonic()
                if now >= next_sample and last_press is None and emulator in ("Game", "Pickles"):
                    pickles = pickles_state()
                    next_sample = now + .25
                ready = select.select(inputs, [], [], .08 if last_press else .25)[0]
                if keys.fd in ready:
                    keys.check(gesture)
                if home_route in ready:
                    event = home_route.recv(1)
                    if event == b"1":
                        home_down = True
                    elif event == b"0" and home_down:
                        home_down = False
                        gesture.handle("home")
                if last_press is not None and time.monotonic() - last_press > .55:
                    last_press = None
                    if not game:
                        continue
                    return_home(*inspect_session(child.pid, emulator))
            else:
                try:
                    return child.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
    except KeyboardInterrupt:
        return stop_group()
    finally:
        if keys.fd is not None:
            os.close(keys.fd)
        if home_route:
            home_route.close()
            GAME_HOME.unlink(missing_ok=True)
        if psp_keyboard is not None:
            os.close(psp_keyboard)
    if child.returncode:
        print(f"{emulator} exited with status {child.returncode}", file=sys.stderr)
        if emulator == "muOS menu":
            details = gfx.read("/tmp/crs_go")
            if details:
                print(details, file=sys.stderr)
    return child.returncode


PANEL_COMMANDS = {20: "quicksave", 21: "quickload", 22: "quit", 23: "game-settings", 24: "exit",
                  25: "drastic-quit", 26: "psp-save", 27: "psp-load", 28: "psp-slot", 29: "psp-quit", 30: "exit-game",
                  31: "terminal-settings", 32: "home-exit"}

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda _sig, _frame: signal.raise_signal(signal.SIGINT))
    if sys.argv[1] == "--panel":
        route_fd = int(sys.argv[5]) if len(sys.argv) > 5 else -1
        action = panel(sys.argv[2], sys.argv[3] == "1", sys.argv[4],
                       route_fd if route_fd >= 0 else None, sys.argv[6:7] == ["1"],
                       int(sys.argv[7]) if len(sys.argv) > 7 else None)
        sys.exit(next((code for code, command in PANEL_COMMANDS.items() if command == action), 0))
    else:
        sys.exit(monitor(sys.argv[1], sys.argv[2:]))
