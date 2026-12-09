"""Rasterize the supplied logo and small controller UI assets for muOS."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--wallpaper", type=Path)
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
for name in ("home", "settings", "clock", "title", "empty", "play"):
    image = Image.new("RGBA", (32, 32))
    pen = ImageDraw.Draw(image)
    if name == "home":
        pen.polygon([(3,14),(16,3),(29,14),(26,17),(24,15),(24,27),(19,27),(19,19),
                     (13,19),(13,27),(8,27),(8,15),(6,17)], fill=palette)
    elif name == "settings":
        pen.ellipse((6,6,26,26), outline=palette, width=5)
        for x,y in ((14,2),(14,25),(2,14),(25,14),(5,5),(5,22),(22,5),(22,22)):
            pen.rounded_rectangle((x,y,x+5,y+5), radius=1, fill=palette)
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
    else:
        pen.polygon([(11,6),(26,16),(11,26)], fill=palette)
    image.save(icons / (name+".png"))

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
if args.wallpaper:
    with Image.open(args.wallpaper) as photo:
        fitted = ImageOps.fit(photo.convert("RGB"), (640, 480), Image.Resampling.LANCZOS)
        fitted.save(walls / "wall-Image-Moonrise.png", optimize=True)
