#!/usr/bin/env python3
"""Compose a new-card image with SourAppleOS integrated into the muOS rootfs."""

import argparse
import gzip
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from zlib import crc32

SOURCE = Path(__file__).resolve().parent
PROJECT = SOURCE.parent
BASE_SHA256 = "e0268b5b8bc66cf8950c925384ec888df5186ac2ffbcd6a34b5b6900e86a8540"
UPSTREAM_FRONTEND = "/opt/muos/script/mux/frontend.sh"
RELEASE_SCRIPT = "/opt/muos/script/system/os_release.sh"
BLOCK = 1024 * 1024


def root_extent(stream):
    stream.seek(512)
    header = stream.read(512)
    if header[:8] != b"EFI PART":
        raise ValueError("Expected a GPT disk image with 512-byte sectors")
    table_lba, count, entry_size, checksum = struct.unpack_from("<QIII", header, 72)
    if not 1 <= count <= 256 or not 128 <= entry_size <= 1024:
        raise ValueError("Invalid GPT partition entry geometry")
    stream.seek(table_lba * 512)
    table = stream.read(count * entry_size)
    if crc32(table) != checksum:
        raise ValueError("GPT partition table checksum mismatch")
    roots = []
    for position in range(0, len(table), entry_size):
        entry = table[position:position + entry_size]
        if entry[56:128].decode("utf-16-le").rstrip("\0").lower() != "rootfs":
            continue
        start, end = struct.unpack_from("<QQ", entry, 32)
        if start < 34 or end < start:
            raise ValueError("Invalid rootfs partition boundaries")
        roots.append((start * 512, (end - start + 1) * 512))
    if len(roots) != 1:
        raise ValueError("Expected one rootfs partition in the MustardOS image")
    return roots[0]


def copy_range(source, target, size, fingerprints=None):
    while size:
        chunk = source.read(min(BLOCK, size))
        if not chunk:
            raise ValueError("Base image ended inside a partition")
        if fingerprints is not None:
            fingerprints.append(hashlib.sha256(chunk).digest())
        if fingerprints is not None and chunk.count(0) == len(chunk):
            target.seek(len(chunk), 1)
        else:
            target.write(chunk)
        size -= len(chunk)


def tool(name):
    path = shutil.which(name)
    if path:
        return path
    mac = Path("/opt/homebrew/opt/e2fsprogs/sbin") / name
    if mac.is_file():
        return str(mac)
    raise ValueError(f"Install e2fsprogs to make {name} available")


def install_app(package, name, apps):
    with zipfile.ZipFile(package) as app:
        for item in app.infolist():
            relative = Path(item.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Unsafe path in {package.name}")
            if relative.parts[0] == "application":
                relative = Path(*relative.parts[1:])
            if relative.parts[:1] != (name,) or item.is_dir():
                continue
            target = apps / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with app.open(item) as source, target.open("wb") as out:
                shutil.copyfileobj(source, out)
            target.chmod(0o755 if item.external_attr >> 16 & 0o111 or target.name == "mux_launch.sh" else 0o644)


def build_payload(work):
    stage = work / "payload"
    stage.mkdir()
    with tarfile.open(PROJECT / "WaveOS-overlay.tar.gz") as archive:
        archive.extractall(stage, filter="data")
    themes = stage / "mnt/mmc/MUOS/theme"
    (themes / "mugar").rename(themes / "sourapple")
    subprocess.run([sys.executable, str(SOURCE / "stage-sourapple.py"), str(stage), "--image"], check=True)
    apps = stage / "mnt/mmc/MUOS/application"
    install_app(PROJECT / "packages/OpenCloud-muOS.muxapp", "OpenCloud", apps)
    cloud = apps / "OpenCloud"
    shutil.copy2(SOURCE / "opencloud/mux_launch.sh", cloud / "mux_launch.native.sh")
    for name in ("opencloud", "mux_launch.sh", "mux_launch.native.sh"):
        (cloud / name).chmod(0o755)
    for name, filename, binary in (("rgterm", "rgterm.muxzip", "rgterm"),
                                   ("SimpleTerminal", "SimpleTerminal.muxapp", "simple-terminal")):
        install_app(PROJECT / "packages" / filename, name, apps)
        (apps / name / binary).chmod(0o755)
    for relative in (
        "mnt/mmc/MUOS/theme/sourapple/explorer/run.sh",
        "mnt/mmc/MUOS/theme/sourapple/explorer/offline-data/dictionary.sqlite3",
        "mnt/mmc/MUOS/application/SourApple Music/mux_launch.sh",
        "opt/muos/frontend/custom/sourapple-muxterm",
    ):
        if not (stage / relative).is_file():
            raise ValueError(f"Missing built-in component: {relative}")
    payload = work / "payload.tar.gz"
    with tarfile.open(payload, "w:gz", compresslevel=5) as archive:
        for directory in ("etc", "mnt", "opt"):
            archive.add(stage / directory, arcname=directory)
    return payload


def edit_root(rootfs, work, payload):
    debugfs = tool("debugfs")
    e2fsck = tool("e2fsck")

    def read_file(remote):
        return subprocess.check_output([debugfs, "-R", f"cat {remote}", rootfs])

    stock = read_file(UPSTREAM_FRONTEND)
    if not stock.startswith(b"#!/bin/sh\n"):
        raise ValueError("Could not read the original MustardOS frontend")
    if read_file("/opt/muos/config/system/build").strip() != b"db2a3bd0":
        raise ValueError("Rootfs build ID did not match the supported base")
    release = read_file(RELEASE_SCRIPT)
    names = ((b'OS_NAME="MustardOS"', b'OS_NAME="sourappleOS"'),
             (b'OS_ID="muos"', b'OS_ID="sourappleos"'))
    for old, new in names:
        if release.count(old) != 1:
            raise ValueError("Could not locate the upstream identity settings")
        release = release.replace(old, new)
    release = release.replace(b"\tprintf 'ID=%s", b"\tprintf 'ID_LIKE=muos\\n'\n\tprintf 'ID=%s", 1)
    release_file = work / "os_release.sh"
    release_file.write_bytes(release)
    upstream = work / "muos-frontend.sh"
    upstream.write_bytes(stock)
    service = work / "image-first-boot.sh"
    shutil.copyfile(SOURCE / service.name, service)
    identity = work / "sourapple-release"
    identity.write_text('NAME=sourappleOS\nID=sourappleos\nID_LIKE=muos\nBASE_BUILD_ID=db2a3bd0\n')
    commands = work / "debugfs.commands"
    commands.write_text("\n".join((
        "mkdir /opt/sourapple",
        f'write "{upstream}" /opt/sourapple/muos-frontend.sh',
        "set_inode_field /opt/sourapple/muos-frontend.sh mode 0100755",
        f'write "{payload}" /opt/sourapple/payload.tar.gz',
        f'write "{identity}" /etc/sourapple-release',
        f"rm {RELEASE_SCRIPT}",
        f'write "{release_file}" {RELEASE_SCRIPT}',
        f"set_inode_field {RELEASE_SCRIPT} mode 0100755",
        f"rm {UPSTREAM_FRONTEND}",
        f'write "{service}" {UPSTREAM_FRONTEND}',
        f"set_inode_field {UPSTREAM_FRONTEND} mode 0100755",
        "",
    )))
    subprocess.run([debugfs, "-w", "-f", commands, rootfs], check=True)
    # debugfs scripts may return zero even when an individual command fails.
    if (read_file(UPSTREAM_FRONTEND) != service.read_bytes()
            or read_file("/opt/sourapple/muos-frontend.sh") != stock
            or read_file(RELEASE_SCRIPT) != release
            or read_file("/etc/sourapple-release") != identity.read_bytes()):
        raise ValueError("Rootfs metadata verification failed")
    reader = subprocess.Popen([debugfs, "-R", "cat /opt/sourapple/payload.tar.gz", rootfs], stdout=subprocess.PIPE)
    with reader.stdout, payload.open("rb") as original:
        actual = hashlib.file_digest(reader.stdout, "sha256").digest()
        expected = hashlib.file_digest(original, "sha256").digest()
    if reader.wait() != 0 or actual != expected:
        raise ValueError("Embedded application payload did not match the build")
    subprocess.run([e2fsck, "-fn", rootfs], check=True)


def save_changes(rootfs, delta, fingerprints):
    changed = set()
    with rootfs.open("rb") as source, delta.open("wb") as target:
        for index, expected in enumerate(fingerprints):
            block = source.read(BLOCK)
            if hashlib.sha256(block).digest() != expected:
                changed.add(index)
                target.write(block)
    rootfs.unlink()
    return changed


def write_image(base, image, delta, offset, size, changed):
    with gzip.open(base, "rb") as stream, delta.open("rb") as patches, image.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=1, mtime=0) as writable:
            copy_range(stream, writable, offset)
            for index, position in enumerate(range(0, size, BLOCK)):
                length = min(BLOCK, size - position)
                original = stream.read(length)
                block = patches.read(length) if index in changed else original
                if len(block) != length or len(original) != length:
                    raise ValueError("Unexpected end of partition data")
                writable.write(block)
            shutil.copyfileobj(stream, writable, BLOCK)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    base, output = args.base.resolve(), args.output.resolve()
    if base == output or output.exists():
        parser.error("Choose a new output image path")
    with base.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != BASE_SHA256:
            parser.error("The base archive did not match the pinned Andromeda checksum")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sourapple-image-", dir=output.parent) as directory:
        work = Path(directory)
        print("Building the built-in application payload", flush=True)
        payload = build_payload(work)
        root = work / "rootfs.ext4"
        fingerprints = []
        with gzip.open(base, "rb") as stream:
            offset, size = root_extent(stream)
            print(f"Extracting rootfs ({size // BLOCK} MiB)", flush=True)
            stream.seek(offset)
            with root.open("wb") as part:
                copy_range(stream, part, size, fingerprints)
                part.truncate(size)
        edit_root(root, work, payload)
        delta = work / "rootfs.delta"
        changed = save_changes(root, delta, fingerprints)
        print("Writing the flashable image", flush=True)
        image = work / "output.img.gz"
        write_image(base, image, delta, offset, size, changed)
        with image.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        image.replace(output)
    output.with_suffix(output.suffix + ".sha256").write_text(f"{digest}  {output.name}\n")
    print(output)


if __name__ == "__main__":
    main()
