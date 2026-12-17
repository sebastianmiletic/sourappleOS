"""Keep Home's built-in tile IDs and portable app/game pins in sync."""
import os
from pathlib import Path
import tempfile

HOME = Path(__file__).resolve().parent.parent / "home-slide"
LABELS = ("Explore", "Favourites", "History", "Applications", "Search", "Balatro",
          "Mustard Terminal", "Icarus", "Clamidia", "OpenCloud", "SourApple Music", "Photos")
ART = ("explore", "collection", "history", "apps", "search", "balatro", "terminal",
       "fishy", "chlamydia", "opencloud", "music", "photos")
DEFAULT = [0, 1, 2, 3, 10, 9, 5, 6, 7, 8, 11]
CORE = frozenset((0, 1, 2, 3))
MAX_PINS = 12
BUILTIN_APPS = {"OpenCloud": 9, "SourApple Music": 10, "Photos": 11,
                "Mustard Terminal": 6, "Icarus": 7, "Clamidia": 8}
VERSION = 4


def records():
    found = {}
    for slot in range(MAX_PINS):
        file = HOME / "pins" / f"{slot}.txt"
        try:
            kind, path, title = file.read_text().splitlines()
        except (OSError, ValueError):
            continue
        if kind in ("app", "game") and Path(path).is_absolute() and "\t" not in path:
            found[len(LABELS) + slot] = (kind, Path(path), title)
    return found


def layout():
    try:
        return dict(line.split(" ", 1) for line in (HOME / "layout.txt").read_text().splitlines() if " " in line)
    except OSError:
        return {}


def order_values(fields, pins):
    try:
        version = int(fields.get("version", "1"))
        allowed = {*DEFAULT, *pins}
        order = [index for index in dict.fromkeys(map(int, fields.get("order", "").split())) if index in allowed]
    except ValueError:
        order, version = [], VERSION
    if not order:
        return DEFAULT.copy()
    if version < 2 and 9 not in order:
        order.append(9)
    for index in sorted(CORE):
        if index not in order:
            order.insert(min(index, len(order)), index)
    if version < VERSION:
        if 10 not in order:
            order.insert(order.index(3) + 1, 10)
        if 11 not in order:
            order.append(11)
    return order


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    candidate = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
            candidate = Path(out.name)
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        candidate.replace(path)
    finally:
        if candidate:
            candidate.unlink(missing_ok=True)


def tile_label(index, pins):
    return LABELS[index] if index < len(LABELS) else pins[index][2]


def tile_art(index, pins):
    if index < len(ART):
        return ART[index]
    kind, _, title = pins[index]
    return "pin-youtube" if kind == "app" and title == "YouTube" else "pin-" + kind


def toggle(kind, path, title):
    pins = records()
    fields = layout()
    order = order_values(fields, pins)
    index = BUILTIN_APPS.get(title) if kind == "app" else None
    if kind == "game" and Path(path).name.casefold() == "balatro.sh":
        index = 5
    if index is None:
        path = Path(path)
        if not path.is_absolute() or not path.exists() or any(char in str(path) for char in "\t\r\n"):
            raise ValueError("The item is no longer installed.")
        index = next((i for i, record in pins.items() if record[:2] == (kind, path)), None)
        if index is None:
            index = next((i for i in range(len(LABELS), len(LABELS) + MAX_PINS) if i not in order), None)
            if index is None:
                raise ValueError("Remove a pinned item to make room.")
            file = HOME / "pins" / f"{index - len(LABELS)}.txt"
            atomic(file, f"{kind}\n{path}\n{' '.join(title.split())[:95]}\n")
    added = index not in order
    if added:
        order.append(index)
    else:
        order.remove(index)
    fields.update(version=str(VERSION), order=" ".join(map(str, order)))
    atomic(HOME / "layout.txt", "".join(f"{key} {value}\n" for key, value in fields.items()))
    return added
