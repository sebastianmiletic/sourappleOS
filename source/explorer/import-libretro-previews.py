import concurrent.futures
import io
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request, urlopen

from PIL import Image

LIBRETRO = {
    "PSP": "Sony - PlayStation Portable", "PS": "Sony - PlayStation",
    "NDS": "Nintendo - Nintendo DS", "N64": "Nintendo - Nintendo 64",
    "SFC": "Nintendo - Super Nintendo Entertainment System",
    "FC": "Nintendo - Nintendo Entertainment System", "GBA": "Nintendo - Game Boy Advance",
    "GB": "Nintendo - Game Boy", "GBC": "Nintendo - Game Boy Color",
}
INTEREST = re.compile(
    r"ace combat|asphalt|burnout|crisis core|doom 64|f-zero|f1 2009|fifa|god of war|legacy of kain|"
    r"lego star wars|mario|metal gear solid|need for speed|pokemon|pokémon|shrek|star wars|"
    r"midnight club|out.?run|pro evolution", re.I,
)
STAGE = Path("wave-art-stage")
ORG = "libretro-thumbnails"


def clean(value):
    return re.sub(r"[^a-z0-9]", "", value.casefold().replace("é", "e"))


def collect(system):
    repo = LIBRETRO[system].replace(" ", "_")
    url = f"https://api.github.com/repos/{ORG}/{repo}/git/trees/"
    def tree(ref):
        request = Request(url + ref, headers={"Accept": "application/vnd.github+json"})
        with urlopen(request, timeout=18) as response:
            return json.load(response)["tree"]
    try:
        folders = {item["path"]: item["sha"] for item in tree("master") if item["type"] == "tree"}
        raw = f"https://raw.githubusercontent.com/{ORG}/{repo}/master/"
        return system, [(raw, [(quote(f"{category}/{item['path']}"), item['path'])
                               for item in tree(folders[category]) if item['path'].endswith(".png")])
                        for category in ("Named_Snaps", "Named_Boxarts")]
    except (OSError, KeyError) as error:
        print(f"{system}: {error}", flush=True)
        return system, []


def fetch(row):
    system, catalogue, stem, title = row
    title = re.sub(r"^\d{3,5}\s*-\s*", "", title)
    title = re.split(r"\s*\(", title, maxsplit=1)[0]
    aliases = {
        "proevolutionsoccer2014": {"pes2014proevolutionsoccer", "proevolutionsoccer2014"},
        "starwarsroguesquadron": {"lucasartsstarwarsroguesquadron", "starwarsroguesquadron"},
    }
    folder = STAGE / catalogue / "preview"
    target = folder / (stem + ".jpg")
    if target.exists():
        return f"{title}: already downloaded"
    names = aliases.get(clean(title), {clean(title)})
    for base, candidates in indexes[system]:
        exact = [encoded for encoded, name in candidates if clean(Path(name).stem) == clean(stem)]
        if not exact:
            matches = [(encoded, name) for encoded, name in candidates
                       if clean(re.split(r"\s*\(", Path(name).stem, maxsplit=1)[0]) in names]
            matches.sort(key=lambda item: (not ("(USA)" in item[1] and "(USA)" in stem),
                                           not ("(Europe)" in item[1] and ("(Europe)" in stem or "(E)" in stem)), len(item[1])))
            exact = [item[0] for item in matches[:1]]
        if exact:
            try:
                with urlopen(base+exact[0], timeout=10) as response:
                    data = response.read(2*1024*1024+1)
                if len(data)>2*1024*1024:
                    continue
                with Image.open(io.BytesIO(data)) as original:
                    image = original.convert("RGB")
                    image.thumbnail((720,540))
                    folder.mkdir(parents=True, exist_ok=True)
                    image.save(target, quality=88, optimize=True)
                return f"{title}: {base+exact[0]}"
            except OSError:
                continue
    return f"{title}: artwork unavailable"


rows = [tuple(game) for game in json.loads(Path("wave-art-games.json").read_text()) if INTEREST.search(game[3])]
planned = Path("wave-art-planned.json")
if planned.exists():
    rows = list(dict.fromkeys([*rows, *map(tuple, json.loads(planned.read_text()))]))
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    indexes = dict(pool.map(collect, sorted({row[0] for row in rows})))
    for outcome in pool.map(fetch, rows):
        print(outcome, flush=True)
