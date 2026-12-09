#!/bin/sh
# HELP: Search and play public YouTube videos at handheld resolutions.
# ICON: video
# GRID: YouTube
set -eu
dir=${1:-$(dirname "$0")}
request=$(mktemp /tmp/wave-youtube.XXXXXX)
trap 'rm -f "$request"' EXIT
/opt/muos/frontend/muxterm -s 15 --no-sb-persist -- python3 "$dir/pick-video.py" "$request" || true
if [ -s "$request" ]; then
    python3 - "$request" <<'PY'
import json
from pathlib import Path
import subprocess
import sys
video = json.loads(Path(sys.argv[1]).read_text())
subprocess.run(["/opt/muos/frontend/muxmedia", "--title", video["title"], video["url"]], check=False)
PY
fi
