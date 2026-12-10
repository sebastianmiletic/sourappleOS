"""Apply reversible, hardware-specific launch and layout settings."""

import json
from pathlib import Path
import re
from shutil import copy2

backup = Path("/mnt/mmc/MUOS/development/before-sourapple")
backup.mkdir(parents=True, exist_ok=True)


def update(path, content):
    if content == path.read_text():
        return
    original = backup / str(path).lstrip("/").replace("/", "_")
    if not original.exists():
        copy2(path, original)
    candidate = path.with_suffix(path.suffix + ".sour-new")
    candidate.write_text(content)
    candidate.chmod(path.stat().st_mode & 0o777)
    candidate.replace(path)


# muOS's DVD screensaver uses the theme's 640x480/image/screensaver.png asset.
saver_type = Path("/opt/muos/config/settings/power/saver_type")
if saver_type.is_file():
    update(saver_type, "1\n")

drastic = Path("/opt/muos/share/emulator/drastic-trngaje")
layout = drastic / "resources/bg/640x480/layout.json"
settings = drastic / "resources/settings.json"
if layout.exists() and settings.exists():
    layouts = json.loads(re.sub(r",\s*([}\]])", r"\1", layout.read_text()))["layout"]
    single = next(row for row in layouts if row["screen0_w"] == 0 and
                  (row["screen1_w"], row["screen1_h"]) == (640, 480))
    fields = json.loads(settings.read_text())
    if fields.get("mode") != single["index"]:
        fields["mode"] = single["index"]
        update(settings, json.dumps(fields, indent=2) + "\n")

panel = Path("/mnt/mmc/MUOS/theme/mugar/explorer/game-panel.py")
for path, title, start in (
    (Path("/opt/muos/script/launch/ext-ppsspp.sh"), "PPSSPP", './PPSSPP --pause-menu-exit "$FILE"'),
    (drastic / "launch.sh", "Nintendo DS", './drastic "$1"'),
):
    if path.is_file() and panel.is_file():
        original = path.read_text()
        command = f'python3 "{panel}" "{title}" {start}'
        if command not in original and original.splitlines().count(start) == 1:
            update(path, original.replace("\n" + start + "\n", "\n" + command + "\n", 1))

# Pickles has a separate launcher for each special-purpose core. Keep its
# arguments, environment and normal save/exit handling intact.
for path in sorted(Path("/opt/muos/script/launch").glob("mu-*.sh")):
    if not panel.is_file():
        break
    original = path.read_text()
    command = f'python3 "{panel}" "Pickles"'
    native = r"(?m)^([\t ]*)(/opt/muos/frontend/(?:module/)?muxretro)(?=\s)"
    update(path, re.sub(native, lambda line: f"{line[1]}{command} {line[2]}", original))

homebrew = Path("/mnt/mmc/ROMS/PSP/Minecraft PSP/EBOOT.PBP")
psp = Path("/opt/muos/share/info/content/PSP")
assignment = psp / homebrew.parent.name / "core.cfg"
if homebrew.is_file() and (psp / "core.cfg").exists() and not assignment.exists():
    assignment.parent.mkdir(parents=True, exist_ok=True)
    copy2(psp / "core.cfg", assignment)

# muxfrontend can switch from Home into native modules without relaunching.
# Wrap the native process once and let Home handle its own shortcuts.
boot = Path("/opt/muos/script/var/boot.sh")
if boot.is_file() and panel.is_file():
    original = boot.read_text()
    native = r'(?m)^([ \t]*)("(?:/opt/muos/frontend/(?:module/)?|\$MUOS_FRONTEND_DIR/)\$MODULE" "\$@")$'
    def wrap_native(match):
        indent, invoke = match.groups()
        return (
            f'{indent}if command -v RUN_SOUR_PANEL >/dev/null 2>&1 && [ "$MODULE" = muxfrontend ]; then\n'
            f'{indent}\tRUN_SOUR_PANEL "muOS menu" {invoke}\n'
            f'{indent}else\n{indent}\t{invoke}\n{indent}fi'
        )
    if 'RUN_SOUR_PANEL "muOS menu"' not in original:
        update(boot, re.sub(native, wrap_native, original, count=1))

if boot.is_file() and panel.is_file():
    original = boot.read_text()
    preloaded = (r'(?m)^([ \t]*)LD_PRELOAD=(/opt/muos/frontend/custom/libmugar-launch\.so) '
                 + re.escape(chr(92)) + r'\n[ \t]*("[^"\n]+/\$MODULE" "\$@") \|\|$')
    def wrap_preloaded(match):
        indent, library, invoke = match.groups()
        return (
            f'{indent}if command -v RUN_SOUR_PANEL >/dev/null 2>&1; then\n'
            f'{indent}\tRUN_SOUR_PANEL "muOS menu" env LD_PRELOAD={library} {invoke}\n'
            f'{indent}else\n{indent}\tenv LD_PRELOAD={library} {invoke}\n{indent}fi ||'
        )
    update(boot, re.sub(preloaded, wrap_preloaded, original, count=1))
