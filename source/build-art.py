"""Rasterize the supplied logo and small controller UI assets for muOS."""
import argparse
import math
import random
import sys
from array import array
import wave as wav
import struct
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
from build_wallpapers import build_wallpapers
from explorer.home_pins import ART as HOME_ART, LABELS as HOME_LABELS

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--wallpaper", type=Path)
parser.add_argument("--public-release", action="store_true")
args = parser.parse_args()
project = Path(__file__).resolve().parent.parent
theme = args.output
brand = theme / "wave-brand"
icons = theme / "quick-icons"
walls = theme / "home-slide/wallpapers"
for directory in (brand, icons, walls):
    directory.mkdir(parents=True, exist_ok=True)
source = Image.open(project / "assets/sourapple.jpg").convert("L")
alpha = source.point(lambda value: 255 if value >= 175 else 0)
shadow = Image.new("RGBA", alpha.size, "#f3f2f6")
shadow.putalpha(alpha)
apple = shadow.crop(alpha.getbbox())
boot = Image.new("RGB", (640, 480), "#15151b")
mark = ImageOps.contain(apple, (118, 148), Image.Resampling.NEAREST)
boot.paste(mark, ((640-mark.width)//2, (480-mark.height)//2), mark)
boot.save(project / "sourappleOS.png", optimize=True)
for idx in range(8):
    frame = Image.new("RGBA", (52, 26))
    mark = ImageOps.contain(apple, (20, (18,19,20,21,22,23,23,23)[idx]), Image.Resampling.NEAREST)
    frame.paste(mark, ((52-mark.width)//2-8, (26-mark.height)//2), mark)
    frame.save(brand / f"wave-{idx}.png")
boot_path = theme / "640x480/image/bootlogo.bmp"
boot_path.parent.mkdir(parents=True, exist_ok=True)
boot.save(boot_path)
palette = "#c7ccdb"
battery_charge = Image.new("RGBA", (32, 32))
charge = ImageDraw.Draw(battery_charge)
charge.rounded_rectangle((2, 8, 28, 24), radius=3, outline="#60e49a", width=2)
charge.rectangle((29, 12, 31, 20), fill="#60e49a")
charge.polygon(((17, 9), (11, 17), (15, 17), (13, 23), (21, 14), (16, 14)), fill="#60e49a")
battery_charge.save(icons / "battery-charge.png")
for name in ("home", "settings", "clock", "title", "empty", "play", "pause", "previous", "next",
             "song", "playlist", "search", "add", "download", "save", "load", "slots", "exit", "mods", "vpn"):
    image = Image.new("RGBA", (32, 32))
    pen = ImageDraw.Draw(image)
    if name == "home":
        pen.polygon([(3,14),(16,3),(29,14),(26,17),(24,15),(24,27),(19,27),(19,19),
                     (13,19),(13,27),(8,27),(8,15),(6,17)], fill=palette)
    elif name == "settings":
        pen.ellipse((6,6,26,26), outline=palette, width=5)
        for x,y in ((14,2),(14,25),(2,14),(25,14),(5,5),(5,22),(22,5),(22,22)):
            pen.rounded_rectangle((x,y,x+5,y+5), radius=1, fill=palette)
    elif name == "vpn":
        pen.line(((16, 3), (27, 7), (26, 18), (23, 24), (16, 29), (9, 24),
                  (6, 18), (5, 7), (16, 3)), fill=palette, width=2, joint="curve")
        pen.line(((11, 15), (14, 19), (21, 12)), fill=palette, width=2, joint="curve")
    elif name == "clock":
        pen.ellipse((4,4,28,28), outline=palette, width=3)
        pen.line((16,8,16,16,22,20), fill=palette, width=3)
    elif name == "title":
        pen.line((5,7,27,7), fill=palette, width=3)
        pen.line((16,8,16,25), fill=palette, width=3)
        pen.line((10,25,22,25), fill=palette, width=3)
    elif name == "empty":
        pen.rounded_rectangle((4,4,28,28), radius=6, outline=palette, width=2)
        pen.line((11,16,21,16), fill=palette, width=2)
    elif name == "pause":
        pen.rounded_rectangle((8, 7, 13, 25), 1, fill=palette)
        pen.rounded_rectangle((19, 7, 24, 25), 1, fill=palette)
    elif name == "previous":
        pen.rectangle((5, 7, 8, 25), fill=palette)
        pen.polygon(((10, 16), (25, 7), (25, 25)), fill=palette)
    elif name == "next":
        pen.rectangle((24, 7, 27, 25), fill=palette)
        pen.polygon(((7, 7), (22, 16), (7, 25)), fill=palette)
    elif name == "song":
        pen.line((13, 22, 13, 8, 24, 5, 24, 19), fill=palette, width=3)
        pen.ellipse((6, 19, 15, 26), fill=palette)
        pen.ellipse((17, 16, 26, 23), fill=palette)
    elif name == "playlist":
        for y in (8, 15, 22):
            pen.rounded_rectangle((4, y, 19 if y == 22 else 27, y + 2), 1, fill=palette)
        pen.ellipse((21, 20, 28, 27), fill=palette)
    elif name == "search":
        pen.ellipse((5, 5, 21, 21), outline=palette, width=3)
        pen.line((19, 19, 27, 27), fill=palette, width=3)
    elif name == "add":
        pen.line((7, 16, 25, 16), fill=palette, width=3)
        pen.line((16, 7, 16, 25), fill=palette, width=3)
    elif name == "download":
        pen.line((16, 4, 16, 21), fill=palette, width=3)
        pen.line((9, 15, 16, 22, 23, 15), fill=palette, width=3)
        pen.line((6, 27, 26, 27), fill=palette, width=2)
    elif name in ("save", "load"):
        pen.rounded_rectangle((5, 10, 27, 28), 3, outline=palette, width=2)
        pen.rectangle((10, 9, 22, 12), fill=(0, 0, 0, 0))
        if name == "save":
            pen.line((16, 4, 16, 20), fill=palette, width=2)
            pen.line((11, 15, 16, 20, 21, 15), fill=palette, width=2)
        else:
            pen.line((16, 4, 16, 21), fill=palette, width=2)
            pen.line((11, 9, 16, 4, 21, 9), fill=palette, width=2)
    elif name == "slots":
        pen.rounded_rectangle((5, 5, 22, 21), 3, outline=palette, width=2)
        pen.line((25, 10, 27, 10, 27, 27, 10, 27, 10, 24), fill=palette, width=2)
        pen.line((10, 13, 17, 13), fill=palette, width=2)
    elif name == "exit":
        pen.line((13, 5, 5, 5, 5, 26, 13, 26), fill=palette, width=2)
        pen.line((11, 15, 27, 15), fill=palette, width=2)
        pen.line((21, 9, 27, 15, 21, 21), fill=palette, width=2)
    elif name == "mods":
        pen.rounded_rectangle((6, 6, 26, 26), 4, outline=palette, width=2)
        pen.line((6, 16, 26, 16), fill=palette, width=2)
        pen.line((16, 6, 16, 26), fill=palette, width=2)
    else:
        pen.polygon([(11,6),(26,16),(11,26)], fill=palette)
    image.save(icons / (name+".png"))

# Shared artwork for the app tiles and their compact UI glyphs.
camera = Image.new("RGBA", (160, 160))
draw = ImageDraw.Draw(camera)
draw.rounded_rectangle((18, 42, 142, 126), 14, fill="#183644", outline="#dceaf1", width=6)
draw.rounded_rectangle((49, 28, 91, 49), 5, fill="#dceaf1")
draw.ellipse((56, 59, 111, 114), outline="#dceaf1", width=7)
draw.ellipse((121, 57, 128, 64), fill="#a7d3de")
app_glyphs = {"photos": camera}


def icarus_glyph(kind):
    image = Image.new("RGBA", (160, 160))
    pen = ImageDraw.Draw(image)
    ink = "#e3e3e7"
    if kind == "device":
        pen.rounded_rectangle((43, 43, 117, 117), 12, outline=ink, width=6)
        pen.rounded_rectangle((61, 61, 99, 99), 6, outline=ink, width=5)
        for at in (59, 80, 101):
            pen.line((at, 28, at, 43), fill=ink, width=5)
            pen.line((at, 117, at, 132), fill=ink, width=5)
            pen.line((28, at, 43, at), fill=ink, width=5)
            pen.line((117, at, 132, at), fill=ink, width=5)
    elif kind == "wifi":
        for radius in (25, 46, 67):
            pen.arc((80-radius, 112-radius, 80+radius, 112+radius), 224, 316, fill=ink, width=7)
        pen.ellipse((74, 106, 86, 118), fill=ink)
    elif kind == "bluetooth":
        pen.line(((51, 52), (101, 98), (80, 118), (80, 42), (101, 62), (51, 109)),
                 fill=ink, width=6, joint="curve")
    elif kind == "console":
        pen.rounded_rectangle((25, 39, 135, 121), 12, outline=ink, width=6)
        pen.line(((46, 65), (61, 79), (46, 93)), fill=ink, width=6, joint="curve")
        pen.line((75, 94, 111, 94), fill=ink, width=6)
    elif kind == "gps":
        pen.line(((80, 123), (53, 87), (48, 72)), fill=ink, width=6)
        pen.arc((48, 39, 112, 105), 175, 365, fill=ink, width=6)
        pen.line(((112, 72), (107, 87), (80, 123)), fill=ink, width=6)
        pen.ellipse((69, 61, 91, 83), outline=ink, width=5)
    elif kind == "recon":
        pen.ellipse((38, 38, 122, 122), outline=ink, width=5)
        pen.ellipse((55, 55, 105, 105), outline=ink, width=4)
        pen.line((80, 80, 116, 50), fill=ink, width=6)
        pen.ellipse((75, 75, 85, 85), fill=ink)
    elif kind == "reboot":
        pen.arc((42, 42, 118, 118), 0, 305, fill=ink, width=7)
        pen.line(((109, 43), (110, 64), (90, 63)), fill=ink, width=6, joint="curve")
    else:
        pen.ellipse((37, 37, 123, 123), outline=ink, width=6)
        pen.arc((65, 54, 94, 83), 182, 81, fill=ink, width=6)
        pen.line((80, 80, 80, 91), fill=ink, width=6)
        pen.ellipse((77, 99, 83, 105), fill=ink)
    return image


icarus_cards = (
    ("icarus-device", None, "Device", "Firmware and USB"),
    ("icarus-wifi", None, "Wi-Fi", "Access points and channels"),
    ("icarus-bluetooth", None, "Bluetooth", "Discover BLE devices"),
    ("icarus-gps", None, "GPS", "Receiver status"),
    ("icarus-recon", None, "Recon", "Wi-Fi and BLE inventory"),
    ("icarus-console", None, "Console", "Commands and replies"),
    ("icarus-help", None, "Help", "Command reference"),
    ("icarus-reboot", None, "Reboot", "Restart the ESP32"),
)

def icarus_surface(size, top, bottom, border):
    mask = Image.new("L", size)
    bounds = (0, 0, size[0] - 1, size[1] - 1)
    ImageDraw.Draw(mask).rounded_rectangle(bounds, 12, fill=255)
    panel = ImageOps.colorize(Image.linear_gradient("L"), top, bottom).resize(size).convert("RGBA")
    ImageDraw.Draw(panel).rounded_rectangle(bounds, 12, outline=border)
    panel.putalpha(mask)
    return panel


# A compact, legible four-state signal indicator for the customizable Home header.
for bars in range(4):
    image = Image.new("RGBA", (32, 32))
    pen = ImageDraw.Draw(image)
    for index, height in enumerate((8, 16, 25)):
        x = 4 + index * 9
        tint = palette if index < bars else "#535967"
        pen.rounded_rectangle((x, 29-height, x+4, 29), radius=1, fill=tint)
    image.resize((23, 23), Image.Resampling.LANCZOS).save(icons / f"wifi-{bars}.png")

presets = {
    "Ink": ("#11141d", "#11141d"), "Slate": ("#292d38", "#292d38"),
    "Plum": ("#31273e", "#31273e"), "Pine": ("#18322f", "#18322f"),
    "Steel": ("#344451", "#344451"), "Cacao": ("#403330", "#403330"),
    "Afterglow": ("#1c182f", "#573344"), "Arctic": ("#111a2a", "#335976"),
    "Rose": ("#22172c", "#68424d"), "Dune": ("#241f29", "#69534a"),
    "Aurora": ("#17192c", "#285c59"), "Graphite": ("#181a22", "#414354"),
    "Cobalt": ("#131a40", "#324a83"), "Moss": ("#162427", "#4a5940"),
}
for name, (top, bottom) in presets.items():
    group = "Solid" if top == bottom else "Gradient"
    gradient = ImageOps.colorize(Image.linear_gradient("L"), top, bottom)
    gradient.resize((640, 480)).save(walls / f"wall-{group}-{name}.png", optimize=True)

# Original game-night palettes and oversized card shapes, rather than copied game artwork.
for title, colors in (("Neon Table", ("#10101d", "#172e27", "#8d5a24")),
                      ("Lucky Streak", ("#171322", "#33452a", "#6840a1"))):
    image = ImageOps.colorize(Image.linear_gradient("L"), colors[0], colors[1]).resize((640, 480)).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    for i, color in enumerate(("#e8486a", "#f6cb62", "#53d3a4", "#9e77ff", colors[2])):
        x, y = 60 + i * 108, 66 + (i % 2) * 98
        draw.rounded_rectangle((x, y, x+165, y+238), radius=16, fill=(13, 15, 23, 130), outline=color, width=5)
        draw.ellipse((x+58, y+74, x+108, y+124), fill=color)
        draw.polygon(((x+83, y+130), (x+106, y+160), (x+83, y+190), (x+60, y+160)), fill=color)
    image.convert("RGB").save(walls / f"wall-Balatro-{title.replace(' ', '-')}.png", optimize=True)

# 80s-inspired sunset and horizon grid.
retro = ImageOps.colorize(Image.linear_gradient("L"), "#20183d", "#ed7448").resize((640, 480)).convert("RGB")
draw = ImageDraw.Draw(retro)
draw.ellipse((220, 112, 420, 312), fill="#ffcf70")
for y in range(220, 310, 18):
    draw.rectangle((220, y, 420, y+7), fill="#49304e")
for y in range(310, 480, 22):
    draw.line((0, y, 640, y), fill="#f38caa", width=2)
for x in range(-600, 1300, 72):
    draw.line((320, 304, x, 480), fill="#f38caa", width=2)
retro.save(walls / "wall-Retro-Sunset-Grid.png", optimize=True)

# Low-resolution scenes enlarged with nearest-neighbour scaling for crisp pixels.
for title, sky, ground in (("Starfield", "#11192d", "#313858"), ("Mountain", "#24405c", "#243b35")):
    image = Image.new("RGB", (160, 120), sky)
    draw = ImageDraw.Draw(image)
    if title == "Starfield":
        for x, y, size in ((12,12,2),(37,28,1),(75,13,2),(113,31,1),(145,18,2),(54,67,1),(128,78,1)):
            draw.rectangle((x,y,x+size,y+size), fill="#f5e8bf")
        draw.ellipse((100, 28, 121, 49), fill="#f2c9bb")
        draw.rectangle((100, 35, 121, 40), fill=sky)
    else:
        draw.rectangle((0, 73, 160, 120), fill=ground)
        draw.polygon(((0,84),(35,43),(66,82),(102,31),(160,88),(160,120),(0,120)), fill="#526878")
        draw.polygon(((0,95),(50,59),(92,96),(130,57),(160,88),(160,120),(0,120)), fill=ground)
    image.resize((640,480), Image.Resampling.NEAREST).save(walls / f"wall-Pixel-{title}.png", optimize=True)

if args.wallpaper:
    with Image.open(args.wallpaper) as photo:
        fitted = ImageOps.fit(photo.convert("RGB"), (640, 480), Image.Resampling.LANCZOS)
        fitted.save(walls / "wall-Image-Moonrise.png", optimize=True)

# The stock DVD saver scales the image as a sprite.
ImageOps.contain(apple, (106, 106), Image.Resampling.NEAREST).save(
    theme / "640x480/image/screensaver.png", optimize=True
)

# A small moving ribbon overlays these PSP-inspired gradients in Home.
live = theme / "home-slide/live"
live.mkdir(exist_ok=True)
for title, colors in {
    "Ice": ("#0e1528", "#253b64", "#9ec9fc"),
    "Violet": ("#21172e", "#49345f", "#e2aefe"),
    "Ocean": ("#0c2028", "#20555c", "#8adcd4"),
    "Ember": ("#2b191b", "#633a36", "#fbb58f"),
    "Rose": ("#241927", "#654252", "#f6bfd5"),
}.items():
    bg = ImageOps.colorize(Image.linear_gradient("L"), colors[0], colors[1]).resize((640, 480))
    bg.save(walls / f"wall-Live-{title}.png", optimize=True)
    ribbon = Image.new("RGBA", (768, 126))
    draw = ImageDraw.Draw(ribbon)
    rgb = tuple(bytes.fromhex(colors[2][1:]))
    for band in range(12):
        wave = [(x, round(62 + (24 + band) * math.sin(x / 119 + band / 13) +
                          13 * math.sin(x / 61 + band / 8))) for x in range(0, 774, 6)]
        draw.line(wave, fill=(*rgb, 26 + band * 3), width=1)
    ribbon.save(live / f"{title}.png", optimize=True)

collections = ("assets/wallpapers",) if args.public_release else ("assets/wallpapers", "packages/web-wallpapers")
for collection in collections:
    for wallpaper in sorted((project / collection).glob("*.jpg")):
        with Image.open(wallpaper) as image:
            fitted = ImageOps.fit(image.convert("RGB"), (640, 480), Image.Resampling.LANCZOS)
            fitted.save(walls / f"wall-{wallpaper.stem}.png", optimize=True)

build_wallpapers(walls, live, project / "assets")

with Image.open(project / "assets/icarus1.jpg") as photo:
    icarus = ImageOps.exif_transpose(photo).convert("RGB")
left, top, right, bottom = icarus.convert("L").point(lambda value: 255 if value >= 45 else 0).getbbox()
icarus = icarus.crop((left - 16, top - 16, right + 16, bottom + 16))


def icarus_frame(size):
    art = ImageOps.contain(icarus, size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size)
    canvas.paste(art, ((size[0] - art.width) // 2, (size[1] - art.height) // 2))
    return canvas


icarus_frame((640, 480)).save(walls / "wall-Image-Icarus.png", optimize=True)

tiles = theme / "home-slide"
def tile_font(size, bold=False):
    avenir = Path("/System/Library/Fonts/Avenir.ttc")
    if avenir.is_file():
        return ImageFont.truetype(str(avenir), size, index=2 if bold else 4)
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)


def home_icon(name):
    if name in ("fishy", "terminal", "chlamydia"):
        return icarus_glyph({"fishy": "recon", "terminal": "console", "chlamydia": "device"}[name])
    if name == "photos":
        return camera
    if name == "music":
        mark = Image.new("RGBA", (160, 160))
        glyph = ImageOps.contain(apple, (86, 86), Image.Resampling.NEAREST)
        mark.alpha_composite(glyph, ((160 - glyph.width) // 2, (160 - glyph.height) // 2))
        return mark
    mark = Image.new("RGBA", (160, 160))
    pen = ImageDraw.Draw(mark)
    ink = "#e3e8f2"
    if name == "explore":
        pen.ellipse((38, 38, 122, 122), outline=ink, width=5)
        pen.polygon(((98, 61), (88, 89), (62, 101), (72, 71)), outline=ink, width=4)
    elif name == "collection":
        pen.line(((80, 38), (92, 66), (122, 69), (99, 89), (107, 119), (80, 103),
                  (53, 119), (61, 89), (38, 69), (68, 66), (80, 38)), fill=ink, width=5, joint="curve")
    elif name == "history":
        pen.arc((40, 38, 122, 120), -165, 165, fill=ink, width=5)
        pen.line(((38, 39), (38, 67), (64, 67)), fill=ink, width=5)
        pen.line(((81, 56), (81, 80), (98, 94)), fill=ink, width=5)
    elif name == "search":
        pen.ellipse((39, 39, 101, 101), outline=ink, width=6)
        pen.line((94, 94, 121, 121), fill=ink, width=7)
    elif name == "balatro":
        pen.rounded_rectangle((45, 42, 104, 122), 8, outline=ink, width=5)
        pen.line(((65, 31), (119, 43), (113, 73)), fill=ink, width=5)
        pen.polygon(((74, 63), (88, 80), (74, 97), (60, 80)), fill=ink)
    elif name == "opencloud":
        pen.ellipse((58, 42, 106, 96), fill=ink)
        pen.ellipse((35, 66, 81, 112), fill=ink)
        pen.ellipse((82, 63, 125, 112), fill=ink)
        pen.rectangle((57, 78, 104, 112), fill=ink)
    elif name == "pin-youtube":
        pen.rounded_rectangle((35, 50, 125, 110), 14, outline=ink, width=5)
        pen.polygon(((72, 66), (96, 80), (72, 94)), fill=ink)
    elif name == "pin-game":
        pen.rounded_rectangle((34, 55, 126, 108), 17, outline=ink, width=5)
        pen.line((48, 82, 76, 82), fill=ink, width=5)
        pen.line((62, 68, 62, 96), fill=ink, width=5)
        for x, y in ((94, 84), (108, 74)):
            pen.ellipse((x - 4, y - 4, x + 4, y + 4), fill=ink)
    else:
        for x in (41, 84):
            for y in (41, 84):
                pen.rounded_rectangle((x, y, x + 34, y + 34), 6, outline=ink, width=5)
    return mark


for name, label in (*zip(HOME_ART, HOME_LABELS), ("pin-app", ""), ("pin-game", ""), ("pin-youtube", "YouTube")):
    glyph = home_icon(name)
    for suffix in ("", "-side"):
        with Image.open(project / "assets/home-tile-masks" / f"apps{suffix}.png") as mask:
            alpha = mask.convert("L")
        left, top, right, bottom = alpha.getbbox()
        width, height = right - left, bottom - top
        base = Image.new("RGBA", alpha.size)
        gradient = ("#1d222e", "#111318") if suffix else ("#303848", "#171a24")
        base.paste(ImageOps.colorize(Image.linear_gradient("L"), *gradient).resize((width, height)), (left, top))
        for look in ("icon-only", "icon-corner", "icon-center"):
            art = base.copy()
            corner = look == "icon-corner"
            size = round(width * (.31 if corner else .68))
            x = left + round(width * .06) if corner else (left + right - size) // 2
            center_y = (top + bottom) // 2 if look == "icon-only" else top + round(height * .42)
            y = top + round(height * .045) if corner else center_y - size // 2
            art.alpha_composite(glyph.resize((size, size), Image.Resampling.LANCZOS), (x, y))
            if look != "icon-only" and label:
                ImageDraw.Draw(art).text(((left + right) // 2, top + round(height * .79)), label, anchor="mm",
                                        font=tile_font(round(width * .088)), fill="#e6eaf2")
            art.putalpha(alpha)
            path = tiles / "looks" / look / f"{name}{suffix}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            art.save(path, optimize=True)


for name, _, title, _ in icarus_cards:
    glyph = icarus_glyph(name.removeprefix("icarus-"))
    glyph.save(tiles / f"{name}-glyph.png")
    for suffix, size, top, bottom, border in (
        ("", 300, "#2b2b2e", "#161618", "#414145"),
        ("-side", 184, "#1b1b1e", "#111113", "#2a2a2d"),
    ):
        panel = icarus_surface((size, size), top, bottom, border)
        icon_size = round(size * .50)
        icon = glyph.resize((icon_size, icon_size), Image.Resampling.LANCZOS)
        if suffix:
            icon.putalpha(icon.getchannel("A").point(lambda value: value * 62 // 100))
        offset = (size - icon_size) // 2
        panel.alpha_composite(icon, (offset, offset))
        ImageDraw.Draw(panel).text((size // 2, round(size * .81)), title, anchor="mm",
                                   font=tile_font(round(size * .086)),
                                   fill="#9b9b9f" if suffix else "#eeeeef")
        panel.save(tiles / f"{name}{suffix}.png")

icarus_surface((552, 224), "#28282b", "#151517", "#3a3a3d").save(tiles / "icarus-panel.png")


tile_art = (
    ("balatro", "balatro.jpeg", "Balatro", "Poker roguelike"),
    ("fishy", None, "Icarus", "Device interface"),
    ("chlamydia", None, "Clamidia", "Chondria VPN"),
    ("opencloud", None, "OpenCloud", "Watch and browse"),
    ("music", None, "SourApple Music", "Offline songs and playlists"),
    ("photos", None, "Photos", "Handheld screenshots"),
    ("pin-app", None, "", "Application"),
    ("pin-youtube", None, "YouTube", "Watch videos"),
    ("pin-game", None, "", "Game"),
)
for name, photo, title, subtitle in tile_art:
    for suffix, (footer_y, dim) in {
        "": (255, 255), "-compact": (219, 255), "-bright": (157, 191), "-side": (157, 140)
    }.items():
        alpha = Image.open(project / "assets/home-tile-masks" / f"apps{suffix}.png")
        left, top, right, bottom = alpha.point(lambda value: 255 if value == 255 else 0).getbbox()
        width = right - left
        art_height = footer_y - top
        if name == "fishy":
            frame = icarus_frame((width, art_height))
        elif photo:
            with Image.open(project / "assets" / photo) as source:
                frame = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (width, art_height),
                                     Image.Resampling.LANCZOS)
        elif name == "pin-youtube":
            frame = ImageOps.colorize(Image.linear_gradient("L"), "#291419", "#4d232a").resize((width, art_height))
            pen = ImageDraw.Draw(frame)
            x, y, radius = width // 2, art_height // 2, min(width, art_height) // 4
            pen.rounded_rectangle((x-radius, y-radius*2//3, x+radius, y+radius*2//3),
                                  radius=max(3, radius//4), fill="#de303d")
            pen.polygon(((x-radius//4, y-radius//3), (x+radius//2, y), (x-radius//4, y+radius//3)), fill="#f5e9ee")
        elif name == "chlamydia":
            frame = ImageOps.colorize(Image.linear_gradient("L"), "#101820", "#223b49").resize((width, art_height))
            pen = ImageDraw.Draw(frame)
            x, y = width // 2, art_height // 2
            size = min(width, art_height) // 6
            color = "#a2e3ed"
            pen.rounded_rectangle((x - 2 * size, y - size, x + 2 * size, y + size),
                                  radius=size, outline=color, width=max(2, size // 10))
            pen.line((x, y - size, x, y + size), fill=color, width=max(2, size // 10))
        elif name == "opencloud":
            frame = ImageOps.colorize(Image.linear_gradient("L"), "#161821", "#2b2e39").resize((width, art_height))
            draw = ImageDraw.Draw(frame)
            cloud = "#f3f3f8"
            x, y = width // 2, art_height // 2
            scale = width / 268

            def oval(offsets):
                draw.ellipse(tuple(round((x if i % 2 == 0 else y) + value * scale)
                                   for i, value in enumerate(offsets)), fill=cloud)

            oval((-60, -16, -6, 37))
            oval((-37, -48, 43, 33))
            oval((15, -19, 66, 37))
            draw.rectangle((x - round(34 * scale), y, x + round(40 * scale), y + round(37 * scale)), fill=cloud)
        elif name == "music":
            frame = ImageOps.colorize(Image.linear_gradient("L"), "#101813", "#27372f").resize((width, art_height))
            size = round(min(width, art_height) * .52)
            glyph = ImageOps.contain(apple, (size, size), Image.Resampling.NEAREST)
            frame.paste(glyph, ((width - glyph.width) // 2, (art_height - glyph.height) // 2), glyph)
        else:
            frame = ImageOps.colorize(Image.linear_gradient("L"), "#101e2c", "#356273").resize((width, art_height))
            if name in app_glyphs:
                size = round(width * .62)
                glyph = app_glyphs[name].resize((size, size), Image.Resampling.LANCZOS)
                frame.paste(glyph, ((width - size) // 2, (art_height - size) // 2), glyph)
            elif name == "pin-app":
                with Image.open(icons / "settings.png") as shape:
                    size = width // 2
                    glyph = shape.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
                frame.paste(glyph, ((width - size) // 2, (art_height - size) // 2), glyph)
            else:
                pen = ImageDraw.Draw(frame)
                radius = width // 6
                x, y = width // 2, art_height // 2
                pen.rounded_rectangle((x - radius * 2, y - radius, x + radius * 2, y + radius),
                                      radius=radius // 2, outline="#e3e8f9", width=3)
                pen.ellipse((x-radius//2, y-radius//2, x+radius//2, y+radius//2), outline="#e3e8f9", width=3)
        tile = Image.new("RGB", alpha.size, "#000000")
        tile.paste(frame, (left, top))
        draw = ImageDraw.Draw(tile)
        draw.rectangle((left, footer_y, right - 1, bottom - 1), fill="#ffffff")
        scale = width / 224
        title_size = round(25 * scale)
        label = tile_font(title_size, bold=True)
        while title and label.getlength(title.upper()) + 20 * scale > width:
            title_size -= 1
            label = tile_font(title_size, bold=True)
        draw.text((left + round(10 * scale), footer_y + round(18 * scale)), title.upper(),
                  fill="#000000", font=label, anchor="lt")
        draw.text((left + round(10 * scale), footer_y + round(42 * scale)), subtitle,
                  fill="#848484", font=tile_font(round(15 * scale)), anchor="lt")
        if dim != 255:
            tile = tile.point(lambda value: value * dim // 255)
        tile.putalpha(alpha)
        tile.save(tiles / f"{name}{suffix}.png", optimize=True)

explorer = theme / "explorer"
explorer.mkdir(exist_ok=True)


music_mark = Image.new("RGBA", (29, 29))
logo = ImageOps.contain(apple, (25, 25), Image.Resampling.NEAREST)
music_mark.alpha_composite(logo, ((29 - logo.width) // 2, (29 - logo.height) // 2))
music_mark.save(explorer / "music-mark.png")
for percent in (20, 78):
    splash = Image.new("RGB", (640, 480), "#141824")
    mark = ImageOps.contain(apple, (94, 98), Image.Resampling.NEAREST)
    splash.paste(mark, ((640-mark.width)//2, 145), mark)
    draw = ImageDraw.Draw(splash)
    draw.rounded_rectangle((209, 292, 430, 298), 3, fill="#333d54")
    draw.rounded_rectangle((209, 292, 209+221*percent//100, 298), 3, fill="#c0c9e3")
    splash.save(explorer / f"loading-{percent}.png", optimize=True)

for role, title in (("shutdown", "Shutting down"), ("reboot", "Restarting")):
    splash = Image.new("RGB", (640, 480), "#141824")
    mark = ImageOps.contain(apple, (94, 98), Image.Resampling.NEAREST)
    splash.paste(mark, ((640 - mark.width) // 2, 130), mark)
    draw = ImageDraw.Draw(splash)
    draw.text((320, 261), title, font=tile_font(29, True), fill="#eef2fa", anchor="mm")
    draw.text((320, 303), "sourappleOS", font=tile_font(16), fill="#a3b0c8", anchor="mm")
    splash.save(theme / f"640x480/image/{role}.png", optimize=True)
    (explorer / f"power-{role}-32.raw").write_bytes(splash.tobytes("raw", "BGRX"))
    rgb565 = array("H", ((r >> 3) << 11 | (g >> 2) << 5 | b >> 3 for r, g, b in splash.getdata()))
    if sys.byteorder != "little":
        rgb565.byteswap()
    (explorer / f"power-{role}-16.raw").write_bytes(rgb565.tobytes())

rng = random.Random(45)
with wav.open(str(explorer / "shutter.wav"), "wb") as sound:
    sound.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
    samples = []
    for i in range(1210):
        t = i / 22050
        decay = math.exp(-t * 115)
        samples.append(int((rng.uniform(-1, 1) * .61 + .39 * math.sin(t * 6400)) * 11000 * decay))
    sound.writeframes(struct.pack("<" + "h" * len(samples), *samples))
