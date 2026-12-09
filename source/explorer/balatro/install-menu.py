"""Install the WaveOS Lua menu into the PortMaster-built game archive."""
from pathlib import Path
import os
import sys
import zipfile

source = Path(__file__).with_name("wave_menu.lua")
port = Path("/mnt/mmc/ports/balatro")
target = port / "Balatro_pm"
temp = target.with_suffix(".wave-new")
backup = target.with_suffix(".before-waveos")
hook = b'\n-- WaveOS menu init\nlocal wave_menu = love.filesystem.load("wave_menu.lua")\nif wave_menu then wave_menu() end\n'
with zipfile.ZipFile(target) as current:
    if ("wave_menu.lua" in current.namelist()
            and current.read("wave_menu.lua") == source.read_bytes()
            and hook in current.read("main.lua")):
        sys.exit(0)
    with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for entry in current.infolist():
            if entry.filename == "wave_menu.lua":
                continue
            data = current.read(entry)
            if entry.filename == "main.lua":
                data = data.split(b"\n-- WaveOS menu init\n", 1)[0] + hook
            output.writestr(entry, data)
        output.writestr("wave_menu.lua", source.read_bytes())
with zipfile.ZipFile(temp) as verified:
    assert verified.testzip() is None and hook in verified.read("main.lua")
if not backup.exists():
    try:
        os.link(target, backup)
    except OSError:
        from shutil import copy2
        copy2(target, backup)
temp.replace(target)
