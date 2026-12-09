"""Render the RG351V system view with the original theme graphics."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

style = Path(__file__).resolve().parent / "epic-cody"
assets = json.loads((style / "systems.json").read_text())
font = {
    "small": ImageFont.truetype(str(style / "Acre.otf"), 11),
    "brand": ImageFont.truetype(str(style / "BebasNeue.otf"), 24),
    "title": ImageFont.truetype(str(style / "BebasNeue.otf"), 96),
}

def wrap(value, width):
    line = ""
    for word in value.split():
        candidate = " ".join(filter(None, (line, word)))
        if font["small"].getlength(candidate) > width and line:
            yield line
            line = word
        else:
            line = candidate
    if line:
        yield line

for system, data in assets.items():
    if "poster" not in data:
        continue
    frame = Image.new("RGBA", (640, 480), (0, 0, 0, 255))
    poster = Image.open(style / data["poster"]).convert("RGBA")
    poster = poster.resize((round(poster.width * 480 / poster.height), 480), Image.Resampling.LANCZOS)
    frame.alpha_composite(poster, (640 - poster.width, 0))
    if "controller" in data:
        controller = Image.open(style / data["controller"]).convert("RGBA")
        controller.thumbnail((211,158), Image.Resampling.LANCZOS)
        frame.alpha_composite(controller, (224 + (211-controller.width)//2, 312 + (158-controller.height)//2))
    button = Image.open(style / "enter.png").convert("RGBA")
    frame.alpha_composite(ImageEnhance.Brightness(button).enhance(.345), (2, 230))
    draw = ImageDraw.Draw(frame)
    draw.text((2,45), data.get("summary",""), font=font["small"], fill="white")
    draw.text((2,66), data.get("brand","").upper(), font=font["brand"], fill="white")
    if data.get("title"):
        title = data["title"].upper()
        size = min(96, int(610 * 96 / font["title"].getlength(title)))
        title_font = ImageFont.truetype(str(style/"BebasNeue.otf"), size)
        draw.text((2,98), title, anchor="lt", font=title_font, fill="white")
    for index, line in enumerate(wrap(data.get("description",""), 179)):
        draw.text((2,377+index*12), line, font=font["small"], fill="white")
    frame.convert("RGB").save(style / "systems" / f"{system}.jpg", quality=92, subsampling=0)
