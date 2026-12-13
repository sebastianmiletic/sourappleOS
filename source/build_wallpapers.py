"""Generate native-resolution wallpapers and compact animated overlays."""
import math
import random

from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE = (640, 480)

WAVES = {
    "PSP-Glacier": ("#07101f", "#1c497c", (162, 223, 251)),
    "PSP-Aurora": ("#061619", "#30635a", (143, 247, 207)),
    "PSP-Ultraviolet": ("#110b21", "#553672", (231, 173, 252)),
    "PSP-Cerise": ("#1a0b16", "#78404c", (250, 165, 174)),
}


def gradient(size, first, last):
    return ImageOps.colorize(Image.linear_gradient("L"), first, last).resize(size)


def sky(seed, first, last):
    rng = random.Random(seed)
    image = gradient(SIZE, first, last)
    draw = ImageDraw.Draw(image)
    for _ in range(380):
        x, y = rng.randrange(640), rng.randrange(480)
        shade = rng.randrange(65, 174)
        draw.point((x, y), fill=(shade - 16, shade, min(255, shade + 24)))
    for _ in range(25):
        x, y = rng.randrange(640), rng.randrange(480)
        draw.line((x - 2, y, x + 2, y), fill="#7589ae")
        draw.line((x, y - 2, x, y + 2), fill="#7589ae")
        draw.point((x, y), fill="#dce4f3")
    return image


def wave_overlay(tint):
    sheet = Image.new("RGBA", (1536, 252))
    draw = ImageDraw.Draw(sheet)
    for band in range(38):
        pts = []
        for x in range(0, 1537, 6):
            spread = 22 + 17 * math.sin(x / 360 + 1)
            y = 121 + 47 * math.sin(x / 322 + .4) + 17 * math.sin(x / 155)
            y += (band / 37 - .5) * spread * (1 + .55 * math.sin(x / 173))
            pts.append((x, round(y)))
        alpha = round(22 + 87 * math.sin(math.pi * band / 37) ** 2)
        draw.line(pts, (*tint, alpha), width=2)
    return sheet.resize((768, 126), Image.Resampling.LANCZOS)


def terminal(first, last, tint):
    image = gradient(SIZE, first, last)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=15)
    for y in range(0, 480, 4):
        draw.line((0, y, 640, y), fill=first, width=1)
    lines = ("sourapple@h700:~$ uname -m", "aarch64", "",
             "sourapple@h700:~$ ls /mnt/mmc", "MUOS/  MUSIC/  ROMS/  SAVES/", "",
             "sourapple@h700:~$ _")
    for n, line in enumerate(lines):
        draw.text((35, 74 + 25 * n), line, fill=tint, font=font)
    return image


def dither(source, colors):
    gray = ImageOps.autocontrast(source.convert("L")).resize((320, 240), Image.Resampling.LANCZOS)
    palette = Image.new("P", (1, 1))
    palette.putpalette([component for tone in colors for component in tone]
                       + list(colors[-1]) * (256 - len(colors)))
    tinted = ImageOps.colorize(gray, colors[0], colors[-1])
    return tinted.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB").resize(
        SIZE, Image.Resampling.NEAREST)


def build_wallpapers(walls, live, assets):
    def save(name, image):
        image.save(walls / f"wall-{name}.png", optimize=True)

    for name, (first, last, tint) in WAVES.items():
        save(f"Live-{name}", gradient(SIZE, first, last))
        wave_overlay(tint).save(live / f"{name}.png", optimize=True)

    indigo = sky(30, "#070916", "#263458")
    red = sky(29, "#110b18", "#492e42")
    save("Stars-Deep-Field", indigo)
    save("Stars-Rose-Nebula", red)
    save("Live-Stars-Drift", sky(64, "#080e16", "#1f3548"))
    stars = Image.new("RGBA", (768, 126))
    draw = ImageDraw.Draw(stars)
    rng = random.Random(47)
    for _ in range(64):
        x, y = rng.randrange(768), rng.randrange(126)
        draw.point((x, y), fill=(173, 219, 250, rng.randrange(65, 195)))
    stars.save(live / "Stars-Drift.png", optimize=True)

    for name, palette in {
        "Moonrise-LCD": ((15, 25, 24), (32, 54, 42), (79, 116, 77), (155, 173, 109)),
        "Moonrise-Lavender": ((18, 16, 37), (43, 35, 68), (93, 81, 125), (175, 161, 202)),
    }.items():
        with Image.open(assets / "moonrise.png") as moon:
            save(f"Dither-{name}", dither(ImageOps.fit(moon, SIZE), palette))
    save("Dither-Copper-Sky", dither(red, ((28, 16, 22), (75, 39, 47), (137, 78, 70), (222, 162, 122))))
    save("Terminal-Phosphor-Green", terminal("#0a1512", "#132923", "#79b794"))
    save("Terminal-Amber-Console", terminal("#1b120e", "#33201a", "#c79564"))
    save("Terminal-Ice-Shell", terminal("#101320", "#252e46", "#9baed6"))

    for name, first, last, color in (
        ("Black-Felt", "#090f14", "#1b3633", "#bba177"),
        ("Crimson-House", "#180c16", "#592936", "#edaa91"),
        ("Negative-Deck", "#0c0b20", "#393062", "#c6b9f0"),
    ):
        image = gradient(SIZE, first, last)
        draw = ImageDraw.Draw(image)
        for x in range(-16, 660, 24):
            for y in range(0, 480, 24):
                at = x + (12 if y % 48 else 0)
                draw.point((at, y), fill=color)
        for index, suit in enumerate(("♠", "♥", "♣", "♦")):
            x, y = 74 + 132 * index, 146 + 36 * (index % 2)
            draw.rounded_rectangle((x, y, x + 105, y + 156), 12, fill=first, outline=color, width=2)
            # Suit glyphs are drawn from geometry to avoid font dependencies.
            x, y = x + 53, y + 77
            if suit == "♦":
                draw.polygon(((x, y - 28), (x + 21, y), (x, y + 28), (x - 21, y)), color)
            elif suit == "♥":
                draw.ellipse((x - 22, y - 23, x + 1, y + 1), fill=color)
                draw.ellipse((x - 1, y - 23, x + 22, y + 1), fill=color)
                draw.polygon(((x - 21, y - 4), (x + 21, y - 4), (x, y + 23)), color)
            else:
                draw.ellipse((x - 20, y - 9, x + 2, y + 14), fill=color)
                draw.ellipse((x - 2, y - 9, x + 20, y + 14), fill=color)
                if suit == "♣":
                    draw.ellipse((x - 12, y - 25, x + 12, y), fill=color)
                else:
                    draw.polygon(((x, y - 25), (x + 18, y), (x - 18, y)), color)
                draw.polygon(((x, y + 4), (x + 9, y + 22), (x - 9, y + 22)), color)
        save(f"Balatro-{name}", image)
