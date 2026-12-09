import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent
mc = Path("/Users/sebastianmiletic")
downloads = mc / "Downloads"
trash = mc / ".Trash"
ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", "-S", str(root/"session.sock"), "root@192.168.86.37"]
receipt = Path(__file__).resolve().parent.parent / "rom-import-receipt.tsv"
extensions = {".nds":"NDS",".z64":"N64",".n64":"N64",".sfc":"SFC",".smc":"SFC",".gba":"GBA",
              ".gb":"GB",".gbc":"GBC",".iso":"PSP",".cso":"PSP",".cue":"PS",".bin":"PS",".chd":"PS"}
remote_rename = """
import hashlib, sys
from pathlib import Path
target, stage, digest = map(str, sys.argv[1:])
target, stage = Path(target), Path(stage)
def sha(path):
 with path.open('rb') as file: return hashlib.file_digest(file, 'sha256').hexdigest()
if target.is_file() and sha(target)==digest:
 if stage.is_file(): stage.unlink()
 print('verified existing')
else:
 assert stage.is_file() and sha(stage)==digest, target
 if target.exists():
  target=target.with_name(target.stem + ' [verified copy ' + digest[:8] + ']' + target.suffix)
  if target.exists():
   assert target.is_file() and sha(target)==digest
   stage.unlink()
   print('verified alternate')
   sys.exit(0)
 stage.rename(target)
 print('copied and verified')
"""
def call(*args):
    return subprocess.check_output([*ssh,shlex.join(args)],text=True).strip()

def digest_member(archive, name, pipe=None):
    digest=hashlib.sha256()
    with subprocess.Popen(["bsdtar","-xOf",archive,name],stdout=subprocess.PIPE) as unpack:
        while chunk:=unpack.stdout.read(1024*1024):
            digest.update(chunk)
            if pipe:
                pipe.write(chunk)
        if unpack.wait():
            raise OSError(f"Failed to extract {name}")
    return digest.hexdigest()

parser = argparse.ArgumentParser()
parser.add_argument("--trash-local", action="store_true")
parser.add_argument("--archive", action="append", default=[], help="Import only an exact filename from Downloads")
options = parser.parse_args()
if any(Path(name).name != name for name in options.archive):
    parser.error("--archive accepts a filename in Downloads")
call("true")

for archive in sorted(downloads.iterdir()):
    if options.archive and archive.name not in options.archive:
        continue
    if archive.suffix.casefold() not in (".zip",".7z"):
        continue
    try:
        entries=subprocess.check_output(["bsdtar","-tf",archive],text=True).splitlines()
        members=[PurePosixPath(entry) for entry in entries if PurePosixPath(entry).suffix.lower() in extensions]
        if not members or any(p.is_absolute() or '..' in p.parts or not p.name for p in members):
            continue
        system = "PS" if any(p.suffix.lower()==".cue" for p in members) else extensions[members[0].suffix.lower()]
        if system!="PS" and any(extensions[p.suffix.lower()]!=system for p in members):
            continue
        folder = f"/mnt/mmc/ROMS/{system}"
        if archive.name.startswith("Serious Sam - Next Encounter"):
            folder="/mnt/mmc/MUOS/development/unsupported-games/PS2"
        elif system=="PS" and len(members)>1:
            folder += "/" + next(p.stem for p in members if p.suffix.lower()==".cue")
        call("mkdir","-p",folder)
        checks=[]
        for member in members:
            target=f"{folder}/{member.name}"
            member_id=hashlib.sha256((archive.name+"\0"+str(member)).encode()).hexdigest()[:16]
            stage=f"/mnt/mmc/MUOS/development/.waveos-import-{member_id}.part"
            existing=call("sh","-c",'if [ -f "$1" ]; then sha256sum <"$1"; fi',"sh",target)
            if existing:
                checksum=digest_member(archive,str(member))
            else:
                checksum=None
            if not checksum or existing.split()[0]!=checksum:
                with subprocess.Popen([*ssh, shlex.join(["sh","-c",'cat >"$1"',"sh",stage])],stdin=subprocess.PIPE) as upload:
                    checksum=digest_member(archive,str(member),upload.stdin)
                    upload.stdin.close()
                    if upload.wait():
                        raise OSError("Upload failed")
            status=call("python3","-c",remote_rename,target,stage,checksum)
            checks.append((status,target,checksum))
        local_status="retained"
        if options.trash_local:
            destination=trash/archive.name
            count=1
            while destination.exists():
                destination=trash/f"{archive.stem} ({count}){archive.suffix}"
                count+=1
            shutil.move(archive,destination)
            local_status="moved to Trash"
        with receipt.open("a") as out:
            for status,target,checksum in checks:
                out.write(f"{archive.name}\t{target}\t{checksum}\t{status}\t{local_status}\n")
        print(archive.name, "·", ", ".join(row[0] for row in checks), "·", local_status, flush=True)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"{archive.name}: not moved, {error}", file=sys.stderr, flush=True)
