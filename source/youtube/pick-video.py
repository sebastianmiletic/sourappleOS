"""Find a public YouTube video and hand it off to the muOS player."""

import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlparse

APP = Path(__file__).resolve().parent


def target(value):
    parsed = urlparse(value)
    if parsed.scheme == "https" and parsed.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        return value
    return "ytsearch1:" + value


def main(path):
    print("YouTube\nType a public video URL or search phrase. Start plays the first match.\n")
    while True:
        try:
            query = input("Search or URL: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not query or query == "/exit":
            return
        print("Finding a handheld-quality stream…", flush=True)
        try:
            result = subprocess.run(
                [str(APP / "yt-dlp"), "--ignore-config", "--no-playlist", "--no-warnings",
                 "--js-runtimes", f"quickjs:{APP / 'qjs'}", "--socket-timeout", "10", "--retries", "0",
                 "-f", "best[height<=360]",
                 "--dump-single-json", "--", target(query)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=65, check=True,
            )
            metadata = json.loads(result.stdout)
            video = metadata["entries"][0] if "entries" in metadata else metadata
            link = urlparse(video["url"])
            if link.scheme != "https" or not link.hostname.endswith(".googlevideo.com"):
                raise ValueError("Unexpected video host")
            path.write_text(json.dumps({"url": video["url"], "title": video["title"]}))
            return
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, AttributeError):
            print("No compatible public stream found. Try a different search or URL.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
