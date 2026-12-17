"""Download a verified SourAppleOS overlay and install it before the UI starts."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

REPOSITORY = "sebastianmiletic/sourappleOS"
API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASE = f"https://github.com/{REPOSITORY}/releases/download/"
ARCHIVE = "SourAppleOS-update.tar.gz"
CHECKSUM = ARCHIVE + ".sha256"
STATE = Path("/opt/sourapple/updater")
INTERVAL = 6 * 3600
RETRY = 300
POLL = 10
STATUS = Path("/run/sourapple-update-status.json")
NOTICE = Path("/run/sourapple-update-available")
BASELINE = "rg35xx-pro-db2a3bd0-v1.2.1"
LIMIT = 256 * 1024 * 1024
BOARD = "rg35xx-pro"
BUILD = "db2a3bd0"

EXACT = {
    "etc/profile.d/99-sourapple-terminal.sh",
    "opt/muos/frontend/custom/libmugar-launch.so",
    "opt/muos/frontend/custom/muinput",
    "opt/muos/frontend/custom/sourapple-muxterm",
    "opt/muos/script/mux/frontend.sh",
    "opt/sourapple/terminal-bin/codex",
    "opt/sourapple/update.py",
    "mnt/mmc/MUOS/development/sourapple-configure.py",
    "mnt/mmc/MUOS/logo/sourappleOS.png",
}
TREES = (
    "mnt/mmc/MUOS/theme/sourapple/",
    *(f"mnt/mmc/MUOS/application/{app}/" for app in (
        "SourApple Music", "Photos", "Offline Tools", "File Explorer", "Lock Screen",
        "Clamidia", "YouTube")),
    "opt/sourapple/clamidia/",
)
TAG = re.compile(r"rg35xx-pro-db2a3bd0-v([0-9]+)\.([0-9]+)\.([0-9]+)")


def version(tag):
    match = TAG.fullmatch(tag)
    if not match:
        raise ValueError("Release is for another device or base build")
    return tuple(map(int, match.groups()))


def supported():
    release = Path("/etc/os-release").read_text().splitlines()
    board = subprocess.check_output(
        ["/bin/sh", "-c", '. /opt/muos/script/var/config.sh; GET_VAR device board/name'],
        text=True, timeout=5).strip()
    return f"BUILD_ID={BUILD}" in release and board == BOARD


def fetch(url, target, limit=LIMIT):
    result = subprocess.run([
        "curl", "--disable", "--fail", "--silent", "--show-error", "--location",
        "--proto", "=https", "--proto-redir", "=https", "--max-redirs", "5",
        "--connect-timeout", "10", "--max-time", "180", "--max-filesize", str(limit),
        "--output", str(target), url,
    ], check=False)
    if result.returncode:
        raise OSError(f"GitHub request failed (curl {result.returncode})")
    if target.stat().st_size > limit:
        raise ValueError("Update exceeds the download limit")


def read_version():
    path = STATE / "installed"
    return version(path.read_text().strip()) if path.is_file() else version(BASELINE)


def verify(payload, expected):
    with payload.open("rb") as data:
        digest = hashlib.sha256()
        for block in iter(lambda: data.read(128 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise ValueError("Update checksum did not match")


def digest_from(text):
    if not re.fullmatch(r"[\da-fA-F]{64}(?:\s+\*?[^\r\n]+)?\s*", text, re.ASCII):
        raise ValueError("Invalid release checksum")
    return text.split()[0].lower()


@contextmanager
def lock():
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / "lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        handle.write(text)
        temporary = Path(handle.name)
    temporary.replace(path)


def identity_text(installed, base_version):
    """Name the derived distribution and retain the original compatibility ID."""
    release = '.'.join(map(str, version(installed)))
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', base_version):
        raise ValueError('Invalid base firmware version')
    return (f'NAME=SourAppleOS\nID=sourappleos\nVERSION_ID={release}\n'
            f'VERSION="{release}"\nPRETTY_NAME="SourAppleOS {release}"\n'
            'ID_LIKE=muos\nANSI_COLOR="1;37"\n'
            f'HOME_URL="https://github.com/{REPOSITORY}"\n'
            f'SUPPORT_URL="https://github.com/{REPOSITORY}/issues"\n'
            f'BUILD_ID={BUILD}\nBASE_BUILD_ID={BUILD}\nBASE_VERSION_ID={base_version}\n')


def ensure_identity(root=Path('/')):
    """Persist the SourAppleOS identity without changing the firmware compatibility files."""
    installed = STATE / 'installed'
    tag = installed.read_text().strip() if installed.is_file() else BASELINE
    base_version = (root / 'opt/muos/config/system/version').read_text().strip().split('_', 1)[0]
    identity = identity_text(tag, base_version)
    marker = root / 'etc/sourapple-release'
    os_release = root / 'usr/lib/os-release'
    generator = root / 'opt/muos/script/system/os_release.sh'
    if not generator.is_file() or not os_release.is_file():
        raise OSError('Expected base OS release files are missing')
    # The boot generator reads the installed version marker, falling back to
    # the version shipped by a freshly built SourAppleOS image.
    script = ('''#!/bin/sh
# SourAppleOS distribution release metadata
set -e
release=$(cat /opt/sourapple/updater/installed 2>/dev/null || echo ''' + BASELINE + ''')
version=${release##*-v}
base=$(cat /opt/muos/config/system/version)
base=${base%%_*}
output=$(mktemp /usr/lib/.sourapple-release.XXXXXX)
cat >"$output" <<EOF
NAME=SourAppleOS
ID=sourappleos
VERSION_ID=$version
VERSION="$version"
PRETTY_NAME="SourAppleOS $version"
ID_LIKE=muos
ANSI_COLOR="1;37"
HOME_URL="https://github.com/sebastianmiletic/sourappleOS"
SUPPORT_URL="https://github.com/sebastianmiletic/sourappleOS/issues"
BUILD_ID=db2a3bd0
BASE_BUILD_ID=db2a3bd0
BASE_VERSION_ID=$base
EOF
chmod 644 "$output"
mv -f "$output" /usr/lib/os-release
''')
    original = STATE / 'base-identity'
    original.mkdir(parents=True, exist_ok=True)
    for path, content, mode in ((generator, script, 0o755), (os_release, identity, 0o644),
                                (marker, identity, 0o644)):
        if path.is_file() and path.read_text() == content:
            continue
        backup = original / path.name
        if path.is_file() and not backup.exists():
            shutil.copy2(path, backup)
        atomic_text(path, content)
        path.chmod(mode)


def report(state, **fields):
    atomic_text(STATUS, json.dumps({"state": state, "installed": ".".join(map(str, read_version())),
                                   "checked": int(time.time()), **fields}))
    if state == "available":
        atomic_text(NOTICE, fields["tag"] + "\n")
    else:
        NOTICE.unlink(missing_ok=True)


def wifi_connected():
    try:
        return (Path("/sys/class/net/wlan0/carrier").read_text().strip() == "1"
                and bool(subprocess.check_output(["ip", "-4", "-o", "addr", "show", "dev", "wlan0", "scope", "global"],
                                                 timeout=3).strip()))
    except (OSError, subprocess.SubprocessError):
        return False


def latest_release(work):
    target = work / "release"
    fetch(API, target, 1024 * 1024)
    release = json.loads(target.read_text())
    tag = release["tag_name"]
    if release.get("draft") or release.get("prerelease") or version(tag) <= read_version():
        return None
    assets = {asset["name"]: asset for asset in release["assets"]}
    for name in (CHECKSUM, ARCHIVE):
        asset = assets.get(name, {})
        if asset.get("browser_download_url") != f"{RELEASE}{tag}/{name}":
            raise ValueError(f"Release is missing {name}")
    size = assets[ARCHIVE]["size"]
    if not 0 < size <= LIMIT:
        raise ValueError("Release exceeds the download limit")
    return tag, size


def check():
    with lock(), tempfile.TemporaryDirectory(dir=STATE) as temp:
        queued = STATE / "queued" / "tag"
        if queued.is_file():
            report("queued", tag=queued.read_text())
            return True
        if not wifi_connected():
            report("offline")
            return False
        report("checking")
        release = latest_release(Path(temp))
        if release is None:
            report("current")
        else:
            tag, size = release
            report("available", tag=tag, size=size)
        return True


def queue(accepted_tag):
    with lock(), tempfile.TemporaryDirectory(dir=STATE) as temp:
        work = Path(temp)
        if not wifi_connected():
            raise OSError("Connect to Wi-Fi to download the update")
        release = latest_release(work)
        if not release or release[0] != accepted_tag:
            raise ValueError("Release changed. Check for updates again.")
        tag, size = release
        report("downloading", tag=tag, size=size)
        stage = work / "queued"
        stage.mkdir()
        for asset in (CHECKSUM, ARCHIVE):
            fetch(f"{RELEASE}{tag}/{asset}", stage / asset, 4096 if asset == CHECKSUM else LIMIT)
        verify(stage / ARCHIVE, digest_from((stage / CHECKSUM).read_text()))
        # Reject unsafe archives before offering a restart.
        payload_files(stage / ARCHIVE, work / "validation")
        (stage / "tag").write_text(tag)
        queued = STATE / "queued"
        if queued.exists():
            shutil.rmtree(queued)
        stage.rename(queued)
        report("queued", tag=tag)


def payload_files(payload, directory):
    seen = set()
    total = 0
    with tarfile.open(payload, "r:gz") as archive:
        for member in archive:
            relative = PurePosixPath(member.name)
            if (relative.is_absolute() or ".." in relative.parts
                    or any(part.startswith(".") for part in relative.parts)
                    or not (member.isfile() or member.isdir())):
                raise ValueError(f"Unsafe archive entry: {member.name}")
            if member.isdir():
                continue
            name = relative.as_posix()
            if name in seen or not (name in EXACT or name.startswith(TREES)):
                raise ValueError(f"Unexpected archive file: {name}")
            total += member.size
            if total > 2 * LIMIT or len(seen) >= 12000:
                raise ValueError("Expanded update exceeds its limit")
            seen.add(name)
            dest = directory / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, dest.open("xb") as out:
                shutil.copyfileobj(source, out, 128 * 1024)
            dest.chmod(0o755 if member.mode & 0o111 else 0o644)
    if "opt/muos/script/mux/frontend.sh" not in seen:
        raise ValueError("Update is missing the frontend")
    return seen


def safe_target(root, name):
    target = root / name
    if target.is_symlink() or any(parent.is_symlink() for parent in target.parents if parent != root):
        raise ValueError(f"Update destination is a symlink: {name}")
    return target


def replace(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".sourapple-", dir=target.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        shutil.copy2(source, temporary)
        with temporary.open("rb") as data:
            os.fsync(data.fileno())
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def install(directory, names, root, backup):
    changed = []
    try:
        for name in sorted(names):
            target = safe_target(root, name)
            previous = backup / name
            existed = target.exists()
            if existed:
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, previous)
            replace(directory / name, target)
            changed.append((target, previous if existed else None))
    except Exception:
        for target, previous in reversed(changed):
            if previous:
                replace(previous, target)
            else:
                target.unlink(missing_ok=True)
        raise


def apply():
    with lock():
        queued = STATE / "queued"
        if not queued.is_dir():
            return
        tag = (queued / "tag").read_text()
        if version(tag) <= read_version():
            shutil.rmtree(queued)
            return
        payload = queued / ARCHIVE
        verify(payload, digest_from((queued / CHECKSUM).read_text()))
        with tempfile.TemporaryDirectory(dir="/mnt/mmc/MUOS/development") as stage:
            directory = Path(stage)
            names = payload_files(payload, directory)
            subprocess.run(["/bin/sh", "-n", directory / "opt/muos/script/mux/frontend.sh"], check=True)
            library = directory / "opt/muos/frontend/custom/libmugar-launch.so"
            if library.is_file():
                env = dict(os.environ, LD_PRELOAD=str(library), LD_TRACE_LOADED_OBJECTS="1",
                           LD_WARN="1", LD_BIND_NOW="1")
                link = subprocess.check_output(
                    ["/opt/muos/frontend/muxfrontend"], env=env, text=True,
                    stderr=subprocess.STDOUT, timeout=15)
                if re.search(r"not found|undefined symbol", link):
                    raise ValueError("Updated launcher failed its link check")
            backup = Path(tempfile.mkdtemp(prefix=".update-backup-", dir="/mnt/mmc/MUOS/development"))
            install(directory, names, Path("/"), backup)
        atomic_text(STATE / "installed", tag)
        report("current")
        shutil.rmtree(queued)
        os.sync()


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("apply", "watch", "check", "queue", "identity"):
        return 2
    if not supported():
        report("unsupported")
        return 1
    action = sys.argv[1]
    if action == "apply":
        apply()
        ensure_identity()
        return 0
    if action == "identity":
        ensure_identity()
        return 0
    if action == "check":
        check()
        return 0
    if action == "queue":
        if len(sys.argv) != 3:
            return 2
        queue(sys.argv[2])
        return 0
    ensure_identity()
    with (Path("/run") / "sourapple-updater.pidlock").open("a") as watcher:
        fcntl.flock(watcher, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = False
        next_check = 0
        while True:
            connected = wifi_connected()
            now = time.monotonic()
            if connected and (not previous or now >= next_check):
                try:
                    checked = check()
                    next_check = now + (INTERVAL if checked else RETRY)
                except BlockingIOError:
                    next_check = now + RETRY
                except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                    report("error", message=str(exc))
                    next_check = now + RETRY
            elif not connected and previous and not (STATE / "queued").is_dir():
                report("offline")
            previous = connected
            time.sleep(POLL)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BlockingIOError:
        sys.exit(0)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        report("error", message=str(exc))
        print(exc, file=sys.stderr)
        sys.exit(1)
