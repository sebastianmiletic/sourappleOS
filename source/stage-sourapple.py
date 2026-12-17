"""Build the update payload against the existing muOS overlay."""

from pathlib import Path
from shutil import copy2, copyfileobj, copytree
import subprocess
import sys
import tarfile

from PIL import Image

source = Path(__file__).resolve().parent
project = source.parent
stage = Path(sys.argv[1])
theme = stage / "mnt/mmc/MUOS/theme/sourapple"
theme.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, str(source / "build-art.py"), str(theme),
                "--wallpaper", str(project / "assets/moonrise.png"),
                *(["--public-release"] if "--public-release" in sys.argv[2:] else [])], check=True)
(theme / "name.txt").write_text("sourapple\n")
files = {
    "opt/sourapple/update.py": source / "sourapple-update.py",
    "etc/profile.d/99-sourapple-terminal.sh": source / "explorer/mustard-terminal-profile.sh",
    "opt/muos/frontend/custom/libmugar-launch.so": source / "libmugar-launch.so",
    "opt/muos/frontend/custom/muinput": source / "sourapple-muinput",
    "opt/muos/script/mux/frontend.sh": source / "explorer/frontend.epic",
    "mnt/mmc/MUOS/logo/sourappleOS.png": project / "sourappleOS.png",
    "mnt/mmc/MUOS/development/sourapple-configure.py": source / "configure-handheld.py",
    "opt/sourapple/terminal-bin/codex": source / "explorer/codex-terminal.sh",
}
if (source / "sourapple-muxterm").is_file():
    files["opt/muos/frontend/custom/sourapple-muxterm"] = source / "sourapple-muxterm"
for name in ("browse.py", "customize.py", "display.py", "sharky.py", "icarus_usb.py", "game-panel.py", "game_audio.py", "library.py", "quick-status.sh", "detnsw.py", "home_pins.py", "connectivity.py", "airpods.py", "music_ui.py", "music_store.py", "music_bluetooth.py", "wave-music.py", "wave-controls.sh", "photos.py",
             "BRUCE-UI-LICENSE", "BRUCE-UI-ATTRIBUTION.md", "dolphin-game.sh"):
    files[f"mnt/mmc/MUOS/theme/sourapple/explorer/{name}"] = source / "explorer" / name
for name in ("controller_text.py", "offline_tools.py", "youtube_ui.py", "files_ui.py", "lockscreen.py",
             "clamidia_client.py", "clamidia_ui.py", "power_splash.py", "codex-console.py", "wifi-keepalive.sh", "updates_ui.py"):
    files[f"mnt/mmc/MUOS/theme/sourapple/explorer/{name}"] = source / "explorer" / name
for data in sorted((project / "packages/offline-tools").glob("*")):
    if data.is_file():
        files[f"mnt/mmc/MUOS/theme/sourapple/explorer/offline-data/{data.name}"] = data
if "--image" not in sys.argv[2:] and "--public-release" not in sys.argv[2:]:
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
for name, mode in (("SourApple Music", "music"), ("Photos", "photos"), ("Offline Tools", "offline"),
                   ("File Explorer", "files"), ("Lock Screen", "lock-setup"), ("Clamidia", "clamidia")):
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
chondria = project / "packages/chondria-arm64.tar.gz"
if chondria.is_file() and "--public-release" not in sys.argv[2:]:
    helper = stage / "opt/sourapple/clamidia/chondria"
    helper.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(chondria) as package:
        member = package.getmember("chondria")
        if not member.isfile() or member.size > 32 * 1024 * 1024:
            raise ValueError("Expected the Chondria ARM64 executable")
        with package.extractfile(member) as binary, helper.open("wb") as target:
            header = binary.read(20)
            if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\xb7\x00":
                raise ValueError("Expected a Linux ARM64 ELF executable")
            target.write(header)
            copyfileobj(binary, target)
    helper.chmod(0o755)
    iproute = project / "packages/clamidia-iproute"
    if not (iproute / "bin/ip").is_file():
        raise ValueError("The Clamidia package requires its ARM64 iproute2 tools")
    copytree(iproute, helper.parent / "iproute", dirs_exist_ok=True)
youtube = stage / "mnt/mmc/MUOS/application/YouTube"
youtube.mkdir(parents=True, exist_ok=True)
copy2(source / "youtube/browser-launch.sh", youtube / "mux_launch.sh")
copy2(source / "youtube/mux_launch.sh", youtube / "public-video.sh")
copy2(source / "youtube/pick-video.py", youtube / "pick-video.py")
(youtube / "mux_launch.sh").chmod(0o755)
subprocess.run([sys.executable, str(source / "settings-theme.py"), str(theme)], check=True)
frame = Image.new("RGBA", (640,53))
with Image.open(theme / "wave-brand/wave-7.png") as mark:
    frame.alpha_composite(mark, (11,8))
path = theme / "home-slide/chrome/top.png"
path.parent.mkdir(parents=True, exist_ok=True)
frame.save(path)
