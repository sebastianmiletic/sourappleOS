import json
import os
import re
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MEDIA = Path("/mnt/mmc/MUOS/info/catalogue")
ROM_ROOTS = (Path("/mnt/mmc/ROMS"), Path("/mnt/sdcard/ROMS"))
APPS = (Path("/opt/muos/share/application"), Path("/mnt/mmc/MUOS/application"), Path("/mnt/sdcard/MUOS/application"))
ASSETS = {".png", ".jpg", ".jpeg", ".webp"}
SKIP_DIRS = {"imgs", "images", "media", "saves", "states", "manuals", "preview", "__macosx", "portmaster"}
GAME_EXT = set(".a26 .a52 .a78 .adf .d64 .atr .nes .fds .gb .gbc .gba .sfc .smc .gg .sms .md .gen .sg .32x .bin .cue .gdi .cso .chd .pbp .iso .z64 .n64 .v64 .nds .ngp .ngc .pce .ws .wsc .rom .zip .7z .sh .m3u .prg .tap .dsk .st .lnx .vb .p8 .p8.png .min .scummvm .exe .lha .u1 .88 .j64 .m3u8 .wad .jag .mvs .mx1 .mx2 .cart .cas .jar .rpg .game .pak".split())
PLATFORMS = json.loads((ROOT / "platforms.json").read_text())
MANIFEST = Path("/opt/muos/share/info/manifest/core.json")
INDEX = Path("/run/waveos-rom-index.json")
CUE_TRACK = re.compile(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', re.IGNORECASE | re.MULTILINE)

PLATFORMS.update({"GC": ("GameCube", "arcade"), "WII": ("Wii", "arcade")})

def clean(name):
    return re.sub(r"[^a-z0-9]", "", name.casefold())

def stem(path):
    return path.name[:-7] if path.name.casefold().endswith(".p8.png") else path.stem

RELEASE_TAG = re.compile(
    r"^(?:USA|Europe|Japan|World|Korea|Australia|Asia|Brazil|Canada|China|"
    r"France|Germany|Italy|Spain|Russia|UK|Taiwan|Netherlands|Scandinavia|U|E|J|"
    r"En|Fr|De|Es|It|Nl|Ja|Pt|Sv|No|Da|Fi|Pl|Ko|Zh|Ru|Cs|Hu|Tr)"
    r"(?:,\s*[A-Za-z]{2,16})*$", re.IGNORECASE,
)
RELEASE_REV = re.compile(
    r"^(?:v[0-9.]+|Rev [A-Z0-9]+|NDSi Enhanced|DSi Enhanced|Beta(?: [0-9]+)?|"
    r"Proto(?:type)?|Demo|Virtual Console|Switch Online|Aftermarket|Unl|Eternity|[!]|"
    r"(?:GB Compatible|(?:SGB|GBC) Enhanced|GBC)(?:,\s*(?:GB Compatible|(?:SGB|GBC) Enhanced|GBC))*)$", re.IGNORECASE,
)


def display_title(path):
    if path.name.casefold() == "eboot.pbp":
        return path.parent.name
    title = re.sub(r"^\d{4,}\s*-\s*", "", stem(path))
    if path.parent.name in ("GC", "WII"):
        title = title.removesuffix(".nkit")
    while match := re.search(r"\s*(?:\(([^()]*)\)|\[([^\[\]]*)\])$", title):
        tag = match[1] or match[2]
        if not (RELEASE_TAG.fullmatch(tag) or RELEASE_REV.fullmatch(tag)):
            break
        title = title[:match.start()].strip()
    return title or stem(path)


def games(folder):
    for parent, dirs, files in os.walk(folder):
        here = Path(parent)
        dirs[:] = [name for name in dirs if not name.startswith(".") and name.casefold() not in SKIP_DIRS]
        if folder.name.casefold() == "psp":
            eboot = next((name for name in files if name.casefold() == "eboot.pbp"), None)
            if eboot:
                dirs.clear()
                yield here / eboot
                continue
        tracks = set()
        for cue in (here / name for name in files if name.casefold().endswith(".cue")):
            try:
                content = cue.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            tracks.update(Path(first or second).name.casefold() for first, second in CUE_TRACK.findall(content))
        for name in files:
            path = here / name
            if name.casefold() in tracks:
                continue
            if name.startswith(".") or path.name.casefold() == "gamelist.xml":
                continue
            extension = path.suffix.casefold()
            if folder.name.casefold() == "ports":
                if here == folder and extension == ".sh":
                    yield path
                continue
            if extension == ".md" and folder.name.casefold() != "md":
                continue
            if extension in GAME_EXT or name.casefold().endswith(".p8.png"):
                yield path

FRANCHISES = (
    ("Pokémon", r"poke?mon"),
    ("Star Wars", r"starwars|battlefront"),
    ("Mario", r"(^|super|paper|new|dr|baby)mario|luigismansion|yoshisisland"),
    ("Sonic", r"sonicthehedgehog|^sonic"),
    ("The Legend of Zelda", r"zelda"),
    ("Final Fantasy", r"finalfantasy"),
    ("Need for Speed", r"needforspeed"),
    ("Ridge Racer", r"ridgeracer"),
    ("Street Fighter", r"streetfighter"),
    ("Grand Theft Auto", r"grandtheftauto|^gta"),
    ("Castlevania", r"castlevania"),
    ("Mega Man", r"megaman|rockman"),
    ("Metroid", r"metroid"),
    ("Kirby", r"kirby"),
)


def franchises(platforms):
    grouped = {label: [] for label, _ in FRANCHISES}
    grouped["Other games"] = []
    for _, _, _, _, paths in platforms:
        for path in paths:
            name = clean(display_title(path))
            match = next((label for label, pattern in FRANCHISES if re.search(pattern, name)), "Other games")
            grouped[match].append(path)
    return [(label, label, "arcade", None, sorted(paths, key=lambda path: display_title(path).casefold()))
            for label, paths in grouped.items() if paths]


def catalogue_map():
    manifest = json.loads(MANIFEST.read_text())
    aliases = {}
    for key, entry in manifest.items():
        if not isinstance(entry, dict):
            continue
        target = entry.get("catalogue") or key
        for alias in (key, entry.get("name", ""), *entry.get("friendly", [])):
            aliases.setdefault(clean(alias), target)
    return aliases

def assigned_catalogue(folder, aliases):
    assignment = Path("/opt/muos/share/info/content") / folder.name / "core.cfg"
    if assignment.is_file():
        fields = assignment.read_text(errors="replace").splitlines()
        if len(fields) >= 3 and (MEDIA / fields[2]).is_dir():
            return fields[2]
    return aliases.get(clean(folder.name))

def consoles():
    folders = [folder for base in ROM_ROOTS if base.is_dir()
               for folder in base.iterdir() if folder.is_dir()
               and not folder.name.startswith(".") and folder.name.upper() != "APPS"]
    stamp = sorted([str(folder), folder.stat().st_mtime_ns] for folder in folders)
    try:
        index = json.loads(INDEX.read_text())
        if stamp == index["stamp"] and INDEX.stat().st_mtime + 90 > time.time():
            return [(key, name, art, cat, [Path(file) for file in files])
                    for key, name, art, cat, files in index["consoles"]]
    except (OSError, KeyError, ValueError, TypeError):
        pass
    aliases = catalogue_map()
    found = {}
    for folder in folders:
        key = folder.name.upper()
        items = list(games(folder))
        if not items:
            continue
        name, art = PLATFORMS.get(key, (folder.name, "arcade"))
        platform = found.setdefault(key, (name, art, assigned_catalogue(folder, aliases), []))
        platform[3].extend(items)
    order = dict(zip(PLATFORMS, range(len(PLATFORMS))))
    result = sorted(found.items(), key=lambda value: (order.get(value[0], len(order)), value[1][0].casefold()))
    consoles = [(key, name, art, catalogue, sorted(items, key=lambda file: stem(file).casefold()))
                for key, (name, art, catalogue, items) in result]
    try:
        temporary = INDEX.with_suffix(f".{os.getpid()}.new")
        temporary.write_text(json.dumps({"stamp": stamp, "consoles": consoles}, default=str))
        temporary.replace(INDEX)
    except OSError:
        pass
    return consoles


def applications():
    found = {"Mustard Terminal": "terminal", "Archive Manager": "archive", "Task Toolkit": "task",
             "Icarus": "mugar-sharky"}
    for base in APPS:
        if not base.is_dir():
            continue
        for folder in sorted(base.iterdir()):
            if (folder / "mux_launch.sh").is_file():
                found.setdefault(folder.name, folder)
    return sorted(found.items(), key=lambda item: item[0].casefold())

def stock_art(folder):
    artwork = {}
    for name in ("Imgs", "images", "media"):
        here = folder / name
        if not here.is_dir():
            continue
        for path in sorted(here.iterdir()):
            if path.is_file() and path.suffix.casefold() in ASSETS:
                artwork.setdefault(clean(path.stem), path)
    return artwork

class Favourites:
    """Read and write the top-level MustardOS collection entries."""

    def __init__(self, root=None):
        configured = Path("/run/muos/storage/info/collection")
        self.root = root or (configured if configured.is_dir() else MEDIA.parent / "collection")
        self.entries = {}
        self.reload()

    def reload(self):
        self.entries.clear()
        for record in sorted(self.root.glob("*.cfg")):
            try:
                fields = record.read_text(encoding="utf-8").splitlines()
                if len(fields) < 3 or not Path(fields[0]).is_absolute():
                    continue
                game = Path(fields[0])
                if game.is_file():
                    key = game.resolve()
                    if key in self.entries:
                        self.entries[key][2].append(record)
                    else:
                        self.entries[key] = (fields[2] or stem(game), game, [record])
            except (OSError, UnicodeError):
                continue

    def contains(self, game):
        return game.resolve() in self.entries

    def rows(self, metadata):
        ordered = sorted(self.entries.values(), key=lambda entry: entry[0].casefold())
        return [(title, metadata.get(game, ("Game", None))[0], game) for title, game, _ in ordered]

    def toggle(self, game, title):
        key = game.resolve()
        if key in self.entries:
            for record in self.entries[key][2]:
                record.unlink()
            del self.entries[key]
            return False

        rom_folder = next((root for root in ROM_ROOTS if game.is_relative_to(root)), None)
        if not rom_folder or not game.is_file():
            raise ValueError("Game is outside the library")
        if any(ch in str(game) + title for ch in "\r\n"):
            raise ValueError("Game name contains a line break")

        checksum = 0x811C9DC5
        for byte in os.fsencode(game):
            checksum = ((checksum ^ byte) * 0x01000193) & 0xFFFFFFFF
        filename = game.stem
        while len(os.fsencode(filename)) > 235:
            filename = filename[:-1]
        destination = self.root / f"{filename}-{checksum:08X}.cfg"
        if destination.exists():
            raise FileExistsError(destination)
        self.root.mkdir(parents=True, exist_ok=True)
        system = game.parent.relative_to(rom_folder)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root,
                                             prefix=".favourite-", delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(f"{game}\n{system}\n{title}\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(destination)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        self.entries[key] = (title, game, [destination])
        return True


if __name__ == "__main__":
    consoles()
