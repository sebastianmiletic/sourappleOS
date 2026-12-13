"""Package public reference datasets for the Offline Tools app."""
import argparse
import csv
import json
from pathlib import Path
from shutil import copyfile
import sqlite3
import tarfile

from PIL import Image, ImageDraw

parser = argparse.ArgumentParser()
parser.add_argument("sources", type=Path)
parser.add_argument("destination", type=Path)
args = parser.parse_args()
out = args.destination
out.mkdir(parents=True, exist_ok=True)

with (args.sources / "elements.csv").open(encoding="utf-8-sig", newline="") as source:
    elements = list(csv.DictReader(source))
if len(elements) != 118 or elements[-1].get("AtomicNumber") != "118":
    raise ValueError("Expected all 118 elements from PubChem")
(out / "elements.json").write_text(json.dumps(elements), encoding="utf-8")

world = json.loads((args.sources / "world.geojson").read_text())
atlas = Image.new("RGB", (1600, 800), "#101f32")
draw = ImageDraw.Draw(atlas)
for latitude in range(-60, 90, 30):
    py = round((90 - latitude) * 800 / 180)
    draw.line((0, py, 1600, py), fill="#273945")
for longitude in range(-150, 180, 30):
    px = round((longitude + 180) * 1600 / 360)
    draw.line((px, 0, px, 800), fill="#273945")
for feature in world["features"]:
    geometry = feature["geometry"]
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    for polygon in polygons:
        for index, ring in enumerate(polygon):
            points = [((lon + 180) * 1600 / 360, (90 - lat) * 800 / 180) for lon, lat in ring]
            draw.polygon(points, fill="#42584c" if index == 0 else "#101f32", outline="#72836d")
atlas.save(out / "atlas.png", optimize=True)

for zone in ("Australia/Sydney", "Asia/Tokyo", "Europe/London", "America/New_York"):
    data = Path("/usr/share/zoneinfo") / zone
    if data.is_file():
        copyfile(data, out / (zone.replace("/", "-") + ".tzif"))

database = out / "dictionary.sqlite3"
database.unlink(missing_ok=True)
with tarfile.open(args.sources / "wordnet.tar.gz") as archive, sqlite3.connect(database) as db:
    db.executescript("""
        CREATE TABLE senses (id INTEGER PRIMARY KEY, part TEXT, definition TEXT);
        CREATE TABLE words (word TEXT NOT NULL, sense INTEGER NOT NULL);
    """)
    license_file = archive.extractfile("WordNet-3.0/LICENSE")
    (out / "WordNet-LICENSE.txt").write_bytes(license_file.read())
    next_id = 0
    for pos in ("noun", "verb", "adj", "adv"):
        definitions, entries = [], []
        source = archive.extractfile(f"WordNet-3.0/dict/data.{pos}")
        for raw in source:
            line = raw.decode("utf-8", errors="replace")
            fields, sep, gloss = line.partition("|")
            if not sep or not line[0].isdigit():
                continue
            segments = fields.split()
            count = int(segments[3], 16)
            next_id += 1
            definitions.append((next_id, pos, gloss.strip()))
            entries.extend((word.replace("_", " ").casefold(), next_id)
                           for word in dict.fromkeys(segments[4:4 + count * 2:2]))
        db.executemany("INSERT INTO senses VALUES (?, ?, ?)", definitions)
        db.executemany("INSERT INTO words VALUES (?, ?)", entries)
    db.execute("CREATE INDEX words_lookup ON words(word)")
    db.commit()
(out / "Sources.txt").write_text(
    "World reference map · Natural Earth 1:110m public-domain country boundaries\n"
    "Definitions · Princeton WordNet 3.0. See WordNet-LICENSE.txt\n"
    "Element data · NCBI PubChem Periodic Table\n"
    "This collection works offline after installation.\n",
    encoding="utf-8",
)
