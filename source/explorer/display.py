#!/usr/bin/env python3
"""Wave's controller-driven Home, launched only while the Wave theme is active."""
import ctypes as C
import os
import re
import subprocess
import sys
import time
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STORAGE = Path("/mnt/mmc/MUOS")
SYSTEM = Path("/opt/muos")
RUN = Path("/run/muos")
SDL = C.CDLL("libSDL2-2.0.so.0")
TTF = C.CDLL("libSDL2_ttf-2.0.so.0")
IMG = C.CDLL("libSDL2_image-2.0.so.0")
P, I, U, B, S = C.c_void_p, C.c_int, C.c_uint32, C.c_uint8, C.c_char_p


class Rect(C.Structure):
    _fields_ = [(key, I) for key in ("x", "y", "w", "h")]


class Color(C.Structure):
    _fields_ = [(key, B) for key in ("r", "g", "b", "a")]


def api(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


init = api(SDL, "SDL_Init", I, U)
window = api(SDL, "SDL_CreateWindow", P, S, I, I, I, I, U)
renderer = api(SDL, "SDL_CreateRenderer", P, P, I, U)
logical = api(SDL, "SDL_RenderSetLogicalSize", I, P, I, I)
surface_rgb = api(SDL, "SDL_CreateRGBSurface", P, U, I, I, I, U, U, U, U)
software = api(SDL, "SDL_CreateSoftwareRenderer", P, P)
color = api(SDL, "SDL_SetRenderDrawColor", I, P, B, B, B, B)
rect = api(SDL, "SDL_RenderFillRect", I, P, C.POINTER(Rect))
outline = api(SDL, "SDL_RenderDrawRect", I, P, C.POINTER(Rect))
line = api(SDL, "SDL_RenderDrawLine", I, P, I, I, I, I)
present = api(SDL, "SDL_RenderPresent", None, P)
copy = api(SDL, "SDL_RenderCopy", I, P, P, C.POINTER(Rect), C.POINTER(Rect))
copy_rotated = api(SDL, "SDL_RenderCopyEx", I, P, P, C.POINTER(Rect), C.POINTER(Rect), C.c_double, P, I)
poll = api(SDL, "SDL_PollEvent", I, P)
error = api(SDL, "SDL_GetError", S)
controllers = api(SDL, "SDL_NumJoysticks", I)
is_controller = api(SDL, "SDL_IsGameController", I, I)
controller_open = api(SDL, "SDL_GameControllerOpen", P, I)
controller_close = api(SDL, "SDL_GameControllerClose", None, P)
add_mapping = api(SDL, "SDL_GameControllerAddMapping", I, S)
open_font = api(TTF, "TTF_OpenFont", P, S, I)
size_text = api(TTF, "TTF_SizeUTF8", I, P, S, C.POINTER(I), C.POINTER(I))
render_text = api(TTF, "TTF_RenderUTF8_Blended", P, P, S, Color)
texture = api(SDL, "SDL_CreateTextureFromSurface", P, P, P)
free_surface = api(SDL, "SDL_FreeSurface", None, P)
destroy_texture = api(SDL, "SDL_DestroyTexture", None, P)
texture_alpha = api(SDL, "SDL_SetTextureAlphaMod", I, P, B)
query = api(SDL, "SDL_QueryTexture", I, P, P, P, C.POINTER(I), C.POINTER(I))
load_image = api(IMG, "IMG_LoadTexture", P, P, S)
load_surface = api(IMG, "IMG_Load", P, S)
blit_scaled = api(SDL, "SDL_UpperBlitScaled", I, P, C.POINTER(Rect), P, C.POINTER(Rect))
save_png = api(IMG, "IMG_SavePNG", I, P, S) if hasattr(IMG, "IMG_SavePNG") else None
destroy_renderer = api(SDL, "SDL_DestroyRenderer", None, P)
destroy_window = api(SDL, "SDL_DestroyWindow", None, P)
close_font = api(TTF, "TTF_CloseFont", None, P)
quit_sdl = api(SDL, "SDL_Quit", None)


def make_wallpaper_preview(source, target):
    """Decode to a small disk thumbnail using software surfaces only."""
    if save_png is None:
        return False
    original = load_surface(os.fsencode(source))
    if not original:
        return False
    small = surface_rgb(0, 240, 180, 32, 0xff0000, 0x00ff00, 0x0000ff, 0)
    try:
        if not small or blit_scaled(original, None, small, None) != 0:
            return False
        return save_png(small, os.fsencode(target)) == 0
    finally:
        if small:
            free_surface(small)
        free_surface(original)


def read(path, fallback=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return fallback


def battery():
    supplies = Path("/sys/class/power_supply")
    for entry in (supplies / "axp2202-battery/capacity", *supplies.glob("*/capacity")):
        value = read(entry)
        if value.isdigit() and 0 <= int(value) <= 100:
            return int(value)
    return None


def charging():
    supplies = Path("/sys/class/power_supply")
    online = read(supplies / "axp2202-usb/online")
    if online in ("0", "1"):
        return online == "1" and read(supplies / "axp2202-battery/status") != "Full"
    return any(read(path) == "Charging" for path in supplies.glob("*/status"))


def network():
    for path in Path("/sys/class/net").glob("*"):
        if not (path / "wireless").is_dir():
            continue
        carrier = read(path / "carrier")
        if carrier == "0" or (carrier != "1" and read(path / "operstate") != "up"):
            continue
        try:
            status = subprocess.run(
                ["/usr/sbin/iw", "dev", path.name, "link"], text=True,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=.3,
            ).stdout
            signal = re.search(r"signal:\s*(-?\d+)", status)
            if signal:
                dbm = int(signal[1])
                return 3 if dbm >= -60 else 2 if dbm >= -75 else 1
        except (OSError, subprocess.TimeoutExpired):
            pass
        return 1
    return 0


def bluetooth():
    return any(read(path) == "U" for path in Path("/sys/class/bluetooth").glob("hci*/operstate")) or any(
        read(path / "soft") == "0" and read(path / "hard") == "0"
        for path in Path("/sys/class/rfkill").glob("rfkill*") if read(path / "type") == "bluetooth"
    )


def cpu_sample():
    fields = read("/proc/stat").splitlines()[0].split()[1:9]
    counters = list(map(int, fields))
    return sum(counters), sum(counters[3:5])


def memory():
    values = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+)", read("/proc/meminfo"), re.M))
    total = int(values.get("MemTotal", 1024))
    return (total - int(values.get("MemAvailable", total))) // 1024, total // 1024


def temperatures():
    values = {}
    for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
        name = read(zone / "type")
        value = read(zone / "temp")
        if value.isdecimal():
            values[name] = f"{int(value) / 1000:.0f}°C"
    return values



class Display:
    def __init__(self, *, offscreen=False):
        self.window = self.surface = None
        if init(0 if offscreen else 0x2020) < 0 or TTF.TTF_Init() < 0:
            raise RuntimeError(error())
        if offscreen:
            self.surface = surface_rgb(0, 640, 480, 32, 0xff0000, 0x00ff00, 0x0000ff, 0)
            self.renderer = software(self.surface) if self.surface else None
        else:
            self.window = window(b"sourappleOS", 0, 0, 640, 480, 0x1 | 0x4)
            self.renderer = renderer(self.window, -1, 0x6) if self.window else None
            if not self.renderer and self.window:
                self.renderer = renderer(self.window, -1, 1)
        if not self.renderer:
            raise RuntimeError(error())
        logical(self.renderer, 640, 480)
        self.fonts = {}
        self.font_for(15)
        self.textures = OrderedDict()
        self.art = OrderedDict()
        epic_style = ROOT / "epic-cody"
        self.epic_fonts = {
            "poster": open_font(os.fsencode(epic_style / "BebasNeue.otf"), 70),
            "poster_small": open_font(os.fsencode(epic_style / "BebasNeue.otf"), 50),
            "heading": open_font(os.fsencode(epic_style / "BebasNeue.otf"), 29),
            "count": open_font(os.fsencode(epic_style / "BebasNeue.otf"), 24),
            "body": open_font(os.fsencode(epic_style / "Acre.otf"), 14),
        }

    def box(self, x, y, w, h, tint, frame=False):
        color(self.renderer, *tint, 255)
        (outline if frame else rect)(self.renderer, C.byref(Rect(x, y, w, h)))

    def draw_line(self, x1, y1, x2, y2, tint):
        color(self.renderer, *tint, 255)
        line(self.renderer, x1, y1, x2, y2)

    def rounded(self, x, y, width, height, radius, tint):
        self.box(x, y + radius, width, height - radius * 2, tint)
        for row in range(radius):
            offset = radius - int((radius ** 2 - (radius - row - .5) ** 2) ** .5)
            self.draw_line(x + offset, y + row, x + width - offset - 1, y + row, tint)
            bottom = y + height - row - 1
            self.draw_line(x + offset, bottom, x + width - offset - 1, bottom, tint)

    def font_face(self, path, size):
        key = (path, size)
        if key not in self.epic_fonts:
            self.epic_fonts[key] = open_font(os.fsencode(path), size)
        return key if self.epic_fonts[key] else None

    def font_for(self, size):
        if size not in self.fonts:
            font = open_font(b"/opt/muos/share/font/NotoSans/NotoSans-SemiBold.ttf", size)
            if not font:
                raise RuntimeError(error())
            self.fonts[size] = font
        return self.fonts[size]

    def text_width_for(self, value, size, face=None):
        width = I()
        size_text(self.epic_fonts.get(face) or self.font_for(size), value.encode(), C.byref(width), None)
        return width.value

    def text_width(self, value, face):
        width = I()
        size_text(self.epic_fonts.get(face) or self.font_for(15), value.encode(), C.byref(width), None)
        return width.value

    def text(self, value, x, y, size=15, tint=(234, 233, 235), *,
             face=None, align="left", max_width=None):
        key = (value, size, tint, face)
        if key not in self.textures:
            font = self.epic_fonts.get(face) or self.font_for(size)
            surface = render_text(font, value.encode(), Color(*tint, 255))
            if not surface:
                return
            tex = texture(self.renderer, surface)
            free_surface(surface)
            if not tex:
                return
            w, h = I(), I()
            query(tex, None, None, C.byref(w), C.byref(h))
            self.textures[key] = tex, w.value, h.value
            if len(self.textures) > 160:
                _, (old, _, _) = self.textures.popitem(last=False)
                destroy_texture(old)
        self.textures.move_to_end(key)
        tex, w, h = self.textures[key]
        width = min(w, max_width) if max_width is not None else w
        if align == "right":
            x -= width
        elif align == "center":
            x -= width // 2
        source = C.byref(Rect(0, 0, width, h)) if width < w else None
        copy(self.renderer, tex, source, C.byref(Rect(x, y, width, h)))

    def image(self, path, x, y, width, height, *, angle=0, opacity=255, cover=False):
        if path not in self.art:
            self.art[path] = load_image(self.renderer, os.fsencode(path))
            if len(self.art) > 24:
                old = self.art.popitem(last=False)[1]
                if old:
                    destroy_texture(old)
        self.art.move_to_end(path)
        tex = self.art[path]
        if tex:
            bounds = C.byref(Rect(x, y, width, height))
            source = None
            if cover:
                w, h = I(), I()
                if query(tex, None, None, C.byref(w), C.byref(h)) == 0 and w.value > 0 and h.value > 0:
                    cw = min(w.value, max(1, h.value * width // height))
                    ch = min(h.value, max(1, w.value * height // width))
                    source = C.byref(Rect((w.value - cw) // 2, (h.value - ch) // 2, cw, ch))
            if opacity != 255:
                texture_alpha(tex, opacity)
            if angle:
                copy_rotated(self.renderer, tex, source, bounds, angle, None, 0)
            else:
                copy(self.renderer, tex, source, bounds)
            if opacity != 255:
                texture_alpha(tex, 255)

    def release_image(self, path):
        if texture := self.art.pop(path, None):
            destroy_texture(texture)

    def close(self):
        for tex, _, _ in self.textures.values():
            destroy_texture(tex)
        for tex in self.art.values():
            if tex:
                destroy_texture(tex)
        for f in self.fonts.values():
            close_font(f)
        for f in self.epic_fonts.values():
            if f:
                close_font(f)
        destroy_renderer(self.renderer)
        if self.window:
            destroy_window(self.window)
        if self.surface:
            free_surface(self.surface)
        TTF.TTF_Quit()
        quit_sdl()
