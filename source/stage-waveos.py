"""Create the WaveOS restore overlay without cloning a user SD card."""
from pathlib import Path
import shutil
import tarfile
import tempfile

build = Path(__file__).resolve().parent
output = Path("/Users/sebastianmiletic/Coding/WaveOS")
with tempfile.TemporaryDirectory(prefix="waveos-release-") as scratch:
    root = Path(scratch)
    theme = root / "mnt/mmc/MUOS/theme/mugar"
    assets = theme / "640x480"
    home = assets / "image/wall/muxlaunch"
    home.mkdir(parents=True)
    (assets/"scheme").mkdir()
    (theme/"name.txt").write_text("WaveOS\n")
    (theme/"version.txt").write_text("2606.0_ANDROMEDA\n")
    for source in (build/"mugar-build/centered").glob("*.png"):
        shutil.copy2(source, home/source.name)
    shutil.copy2(build/"mugar-build/muxretro.ini",assets/"scheme/muxretro.ini")
    (assets/"scheme/muxlaunch.ini").write_text(
        "[navigation]\nALIGNMENT = 0\n\n[header]\nHEADER_BACKGROUND_ALPHA = 0\n"
        "[footer]\nFOOTER_BACKGROUND_ALPHA = 0\n[misc]\nANIMATED_BACKGROUND = 0\n"
    )
    notification=(build/"mugar-build/wave-notification.ini").read_text()
    with (assets/"scheme/muxlaunch.ini").open("a") as out:
        out.write("\n"+notification)
    (assets/"scheme/muxmessage.ini").write_text(notification)
    shutil.copy2(build/"mugar-build/wave-brand/bootlogo.bmp",assets/"image/bootlogo.bmp")
    for dest, name in {"home-slide":"home-sprites","home-slide/wallpapers":"home-wallpapers",
                       "home-slide/chrome":"home-chrome","quick-icons":"quick-icons","wave-brand":"wave-brand"}.items():
        shutil.copytree(build/"mugar-build"/name,theme/dest,dirs_exist_ok=True)
    explorer = theme/"explorer"
    explorer.mkdir()
    for item in ("run.sh","browse.py","display.py","library.py","customize.py","platforms.json",
                 "game-notes.json","codex-console.py","codex-shell.sh","codex-osk.conf","wave-controls.sh","wave-music.py"):
        shutil.copy2(build/"explorer"/item, explorer/item)
    for name in ("art","balatro"):
        shutil.copytree(build/"explorer"/name, explorer/name,ignore=shutil.ignore_patterns("__pycache__"))
    style = explorer/"epic-cody"
    (style/"systems").mkdir(parents=True)
    for name in ("Acre.otf","BebasNeue.otf","CREDITS.txt","background.png","game-frame.png"):
        shutil.copy2(build/"explorer/epic-cody"/name,style/name)
    for file in (build/"explorer/epic-cody/systems").glob("*.jpg"):
        if not file.name.endswith("-poster.jpg"):
            shutil.copy2(file,style/"systems"/file.name)
    shutil.copytree(build/"wave-terminal",root/"mnt/mmc/MUOS/application/Wave Terminal")
    (root/"mnt/mmc/MUOS/logo").mkdir()
    shutil.copy2(build/"mugar-build/wave-brand/WaveOS.png",root/"mnt/mmc/MUOS/logo/WaveOS.png")
    for source, target in [
        ("mugar-build/libmugar-slide.so","opt/muos/frontend/custom/libmugar-launch.so"),
        ("mugar-build/boot.mugar","opt/muos/script/var/boot.sh"),
        ("explorer/frontend.epic","opt/muos/script/mux/frontend.sh"),
    ]:
        dest=root/target
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(build/source,dest)
        dest.chmod(0o755)
    temp=output/"WaveOS-overlay.tar.gz.new"
    with tarfile.open(temp,"w:gz") as archive:
        for folder in ("mnt","opt"):
            archive.add(root/folder,arcname=folder)
    with tarfile.open(temp) as archive:
        assert archive.getmember("opt/muos/frontend/custom/libmugar-launch.so").size > 10000
        assert archive.getmember("mnt/mmc/MUOS/theme/mugar/explorer/browse.py").size > 10000
    temp.replace(output/"WaveOS-overlay.tar.gz")
    print(output/"WaveOS-overlay.tar.gz")
