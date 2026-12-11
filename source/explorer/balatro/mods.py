"""Stage Balatro add-ons and apply the selected set between game processes."""

import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import urllib.request
import zipfile

PORT = Path("/mnt/mmc/ports/balatro")
SAVE = PORT / "saves"
ACTIVE = SAVE / "love/Balatro_pm/Mods"
STAGED = SAVE / "wave-mods"
UPDATES = SAVE / "wave-mod-updates"
PENDING = SAVE / "wave-mods-pending.json"
LOADER = PORT / "liblovely.so"
CATALOGUE = {
    "Steamodded": ("Steamodded/smods", "main"),
    "Talisman": ("MathIsFun0/Talisman", "main"),
    "Cryptid": ("SpectralPack/Cryptid", "main"),
    "Amulet": ("frostice482/amulet", "main"),
    "HandyBalatro": ("SleepyG11/HandyBalatro", "main"),
}


def write(path, content):
    candidate = path.with_suffix(path.suffix + ".new")
    candidate.write_text(content)
    candidate.replace(path)


def folders(directory):
    return {entry.name for entry in directory.iterdir() if entry.is_dir() and entry.name != "lovely"}


def staged_selection():
    return set(json.loads(PENDING.read_text())) if PENDING.is_file() else folders(ACTIVE)


def inventory():
    current, desired = folders(ACTIVE), staged_selection()
    updates = folders(UPDATES)
    rows = []
    for name in sorted(current | desired | folders(STAGED) | updates):
        state = "ON" if name in current else "OFF"
        if (name in desired) != (name in current):
            state = "ON after restart" if name in desired else "OFF after restart"
        elif name in desired and name in updates:
            state = "Update ready"
        rows.append(f"{name}\t{state}")
    write(SAVE / "wave-mods-index.txt", "\n".join(rows) + "\n")
    marker = SAVE / "wave-mods-restart"
    if desired != current or desired & updates:
        marker.touch()
    else:
        marker.unlink(missing_ok=True)


def replace_directory(source, target):
    with tempfile.TemporaryDirectory(dir=target.parent) as backup:
        previous = Path(backup) / "previous"
        if target.exists():
            target.rename(previous)
        try:
            source.rename(target)
        except OSError:
            if previous.exists():
                previous.rename(target)
            raise


def update(name):
    repo, branch = CATALOGUE[name]
    url = f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}"
    with urllib.request.urlopen(url, timeout=18) as response:
        payload = response.read(24 * 1024 * 1024 + 1)
    if len(payload) > 24 * 1024 * 1024:
        raise ValueError("The download is too large.")
    with tempfile.TemporaryDirectory(dir=STAGED) as area, zipfile.ZipFile(io.BytesIO(payload)) as archive:
        root = Path(area)
        if sum(item.file_size for item in archive.infolist()) > 70 * 1024 * 1024:
            raise ValueError("The extracted add-on is too large.")
        for entry in archive.infolist():
            parts = Path(entry.filename).parts
            if not parts or Path(entry.filename).is_absolute() or ".." in parts or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("Unsafe path found in the add-on archive.")
        archive.extractall(root)
        sources = list(root.iterdir())
        if len(sources) != 1 or not sources[0].is_dir():
            raise ValueError("The archive has an unexpected layout.")
        target = UPDATES if name in folders(ACTIVE) else STAGED
        replace_directory(sources[0], target / name)


def apply_compatibility():
    smods = ACTIVE / "Steamodded"
    rules = (
        (smods / "src/overrides.lua", "G.FUNCS.HUD_blind_debuff = function(e)\n",
         "G.FUNCS.HUD_blind_debuff = function(e)\n\tif e.UIBox ~= G.HUD_blind then return end -- WaveOS HUD\n"),
        (smods / "lovely/scoring_calculation.toml",
         'e.config._w, e.config._h, G.ASSET_ATLAS["ui_1"]',
         'e.config._w or 2.5, e.config._h or 2.5, G.ASSET_ATLAS["ui_1"]'),
    )
    for path, stock, patched in rules:
        if path.is_file():
            source = path.read_text()
            if source.count(stock) == 1 and patched not in source and "The PortMaster HUD invokes" not in source:
                write(path, source.replace(stock, patched))


def apply_selection():
    desired = staged_selection()
    # The retired BMM package injects an unconditional startup error.
    desired.discard("Multiplayer")
    available = folders(ACTIVE) | folders(STAGED) | folders(UPDATES)
    if not desired <= available:
        raise ValueError("A selected mod is no longer available.")
    for name in sorted(folders(ACTIVE) - desired):
        replace_directory(ACTIVE / name, STAGED / name)
    for name in sorted(folders(UPDATES)):
        replace_directory(UPDATES / name, (ACTIVE if name in folders(ACTIVE) else STAGED) / name)
    for name in sorted(desired - folders(ACTIVE)):
        (STAGED / name).rename(ACTIVE / name)
    apply_compatibility()
    PENDING.unlink(missing_ok=True)


def toggle(name):
    desired = staged_selection()
    available = folders(ACTIVE) | folders(STAGED) | folders(UPDATES)
    if name not in available:
        raise ValueError("Mod is unavailable.")
    if name == "Multiplayer" and name not in desired:
        raise ValueError("Legacy Multiplayer is retired. Current online play requires Steam.")
    if name in desired:
        if name == "Steamodded":
            desired.clear()
        else:
            desired.remove(name)
            if name == "Amulet":
                desired.discard("Cryptid")
    else:
        if not LOADER.is_file():
            raise ValueError("The ARM64 mod loader is unavailable.")
        requirements = set()
        if name != "Steamodded":
            requirements.add("Steamodded")
        if name == "Cryptid":
            requirements.add("Amulet")
        if missing := requirements - available:
            raise ValueError("Install " + ", ".join(sorted(missing)) + " first.")
        desired.update(requirements | {name})
        if name in ("Amulet", "Cryptid"):
            desired.discard("Talisman")
        elif name == "Talisman":
            desired.difference_update(("Amulet", "Cryptid"))
    write(PENDING, json.dumps(sorted(desired)))
    return "Restart Balatro to apply your selection."


if __name__ == "__main__":
    for path in (ACTIVE, STAGED, UPDATES):
        path.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1]
    exit_code = 0
    try:
        if mode == "install":
            update(sys.argv[2])
            message = "Download complete. Restart to apply active updates."
        elif mode == "toggle":
            message = toggle(sys.argv[2])
        elif mode == "apply":
            apply_selection()
            message = "Mod selection applied."
        else:
            message = "A toggles a mod. Restart applies pending changes."
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        message = f"Could not change add-on: {error}"
        exit_code = 1
    inventory()
    write(SAVE / "wave-mods-result.txt", message + "\n")
    sys.exit(exit_code)
