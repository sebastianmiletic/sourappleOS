"""Fetch the dharmx/walls image inventory and normalize each image to the RG35XX Pro."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha1
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
import json
import re
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageOps

tree = json.loads(Path(sys.argv[1]).read_text())
output = Path(sys.argv[2])
output.mkdir(parents=True, exist_ok=True)
base = "https://raw.githubusercontent.com/dharmx/walls/" + tree["sha"] + "/"
formats = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4"}
entries = [entry for entry in tree["tree"] if entry["type"] == "blob"
           and Path(entry["path"]).suffix.casefold() in formats
           and "/" in entry["path"] and entry["path"].split("/")[0] not in (".github", "docs", "scripts")]
if tree.get("truncated"):
    raise ValueError("Incomplete repository inventory")


def download(entry):
    path = entry["path"]
    category = path.split("/")[0].replace("-", "_")
    title = re.sub(r"[^a-zA-Z0-9_-]", "-", Path(path).stem).strip("-")[:50] or "Wallpaper"
    name = f"wall-Dharmx_{category}-{title}-{sha1(path.encode()).hexdigest()[:8]}.png"
    dest = output / name
    if dest.is_file():
        return path, True
    for attempt in range(3):
        try:
            with urlopen(Request(base + quote(path), headers={"User-Agent": "SourAppleOS wallpaper importer"}), timeout=35) as response:
                payload = response.read(entry["size"] + 1)
            if len(payload) != entry["size"]:
                raise ValueError("Image length does not match the repository")
            if Path(path).suffix.casefold() == ".mp4":
                with tempfile.TemporaryDirectory() as temp:
                    source = Path(temp) / "video.mp4"
                    source.write_bytes(payload)
                    still = Path(temp) / "still.png"
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source),
                                    "-frames:v", "1", str(still)], check=True, timeout=25)
                    with Image.open(still) as frame:
                        image = ImageOps.fit(frame.convert("RGB"), (640, 480))
            else:
                with Image.open(BytesIO(payload)) as frame:
                    image = ImageOps.fit(ImageOps.exif_transpose(frame).convert("RGB"), (640, 480))
            pending = dest.with_suffix(".tmp")
            image.save(pending, format="PNG", compress_level=3)
            pending.replace(dest)
            return path, True
        except Exception as exc:
            if attempt == 2:
                return f"{path}: {type(exc).__name__}: {exc}", False
            time.sleep(attempt + 1)


def main():
    completed = 0
    failures = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        for result in as_completed(pool.submit(download, entry) for entry in entries):
            path, success = result.result()
            if not success:
                failures.append(path)
            completed += 1
            if completed % 50 == 0 or completed == len(entries):
                print(f"{completed}/{len(entries)}, {len(failures)} failures", flush=True)
    print("\n".join(failures), flush=True)
    (output.parent / "dharmx-failures.txt").write_text("\n".join(failures))
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
