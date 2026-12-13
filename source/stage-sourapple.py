"""Build the update payload against the existing muOS overlay."""

from pathlib import Path
from shutil import copy2
import re
import subprocess
import sys

from PIL import Image

source = Path(__file__).resolve().parent
project = source.parent
stage = Path(sys.argv[1])
theme = stage / "mnt/mmc/MUOS/theme/sourapple"
theme.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, str(source / "build-art.py"), str(theme),
                "--wallpaper", str(project / "assets/moonrise.png")], check=True)
(theme / "name.txt").write_text("sourapple\n")
files = {
    "opt/muos/frontend/custom/libmugar-launch.so": source / "libmugar-launch.so",
    "opt/muos/frontend/custom/muinput": source / "sourapple-muinput",
    "opt/muos/script/mux/frontend.sh": source / "explorer/frontend.epic",
    "mnt/mmc/MUOS/logo/sourappleOS.png": project / "sourappleOS.png",
    "mnt/mmc/MUOS/development/sourapple-configure.py": source / "configure-handheld.py",
}
if (source / "sourapple-muxterm").is_file():
    files["opt/muos/frontend/custom/sourapple-muxterm"] = source / "sourapple-muxterm"
for name in ("browse.py", "customize.py", "display.py", "sharky.py", "icarus_usb.py", "game-panel.py", "game_audio.py", "library.py", "quick-status.sh", "detnsw.py", "home_pins.py", "connectivity.py", "airpods.py", "music_ui.py", "music_store.py", "music_bluetooth.py", "wave-music.py", "wave-controls.sh", "photos.py",
             "BRUCE-UI-LICENSE", "BRUCE-UI-ATTRIBUTION.md", "dolphin-game.sh"):
    files[f"mnt/mmc/MUOS/theme/sourapple/explorer/{name}"] = source / "explorer" / name
for name in ("controller_text.py", "offline_tools.py", "youtube_ui.py"):
    files[f"mnt/mmc/MUOS/theme/sourapple/explorer/{name}"] = source / "explorer" / name
for data in sorted((project / "packages/offline-tools").glob("*")):
    if data.is_file():
        files[f"mnt/mmc/MUOS/theme/sourapple/explorer/offline-data/{data.name}"] = data
for wallpaper in sorted((project / "packages/extra-wallpapers").glob("wall-*.png")):
    files[f"mnt/mmc/MUOS/theme/sourapple/home-slide/wallpapers/{wallpaper.name}"] = wallpaper
files["mnt/mmc/MUOS/theme/sourapple/explorer/detnsw-ca.pem"] = project / "assets/detnsw-ca.pem"
for name in ("wave_menu.lua", "mods.py", "install-menu.py"):
    files[f"mnt/mmc/MUOS/theme/sourapple/explorer/balatro/{name}"] = source / "explorer/balatro" / name
for target, original in files.items():
    path = stage / target
    path.parent.mkdir(parents=True, exist_ok=True)
    copy2(original, path)
    if target.endswith("/frontend.sh"):
        path.chmod(0o755)
for name, mode in (("SourApple Music", "music"), ("Photos", "photos"), ("Offline Tools", "offline")):
    app = stage / "mnt/mmc/MUOS/application" / name
    app.mkdir(parents=True, exist_ok=True)
    launcher = app / "mux_launch.sh"
    if mode == "offline":
        launcher.write_text("#!/bin/sh\n# HELP: Maps, dictionary, calculator, elements and time tools.\n"
                            ". /opt/muos/script/var/display.sh\nSETUP_SDL_ENVIRONMENT\n"
                            "exec python3 /mnt/mmc/MUOS/theme/sourapple/explorer/browse.py offline\n")
    else:
        launcher.write_text(f"#!/bin/sh\nexec /mnt/mmc/MUOS/theme/sourapple/explorer/run.sh {mode}\n")
    launcher.chmod(0o755)
youtube = stage / "mnt/mmc/MUOS/application/YouTube"
youtube.mkdir(parents=True, exist_ok=True)
copy2(source / "youtube/browser-launch.sh", youtube / "mux_launch.sh")
copy2(source / "youtube/mux_launch.sh", youtube / "public-video.sh")
copy2(source / "youtube/pick-video.py", youtube / "pick-video.py")
(youtube / "mux_launch.sh").chmod(0o755)
blank = (source / "settings-base.ini").read_text()
colors = {"BACKGROUND":"151924", "HEADER_BACKGROUND":"161a25", "FOOTER_BACKGROUND":"161a25",
          "LIST_FOCUS_BACKGROUND":"343d54", "LIST_FOCUS_TEXT":"edf0f8", "LIST_FOCUS_INDICATOR":"69799e",
          "LIST_FOCUS_GLYPH_RECOLOUR":"edf0f8", "HELP_BACKGROUND":"161a25",
          "OSK_BACKGROUND":"181d29", "OSK_ITEM_BACKGROUND_FOCUS":"aeb9d3", "MSG_BACKGROUND":"161a25"}
for key, color in colors.items():
    blank = re.sub(rf"(?m)^{key}\s*=\s*[^\r\n]+", f"{key} = {color}", blank)
for module in ("muxconfig", "muxsetting", "muxgeneral", "muxvisual", "muxhdmi", "muxnetprofile", "muxnetadv"):
    out = theme / f"640x480/scheme/{module}.ini"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(blank)
frame = Image.new("RGBA", (640,53))
with Image.open(theme / "wave-brand/wave-7.png") as mark:
    frame.alpha_composite(mark, (11,8))
path = theme / "home-slide/chrome/top.png"
path.parent.mkdir(parents=True, exist_ok=True)
frame.save(path)
