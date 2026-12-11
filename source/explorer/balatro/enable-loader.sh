#!/bin/sh
# Install an ARM64 Lovely build without enabling any saved mod.
set -eu
candidate=${1:?Pass the path to the verified ARM64 Lovely shared library}
port=/mnt/mmc/ports/balatro
launcher=/mnt/mmc/ROMS/Ports/Balatro.sh
test -f "$launcher" && test -f "$port/Balatro_pm"
check=$(ldd -r "$candidate" 2>&1)
if printf '%s\n' "$check" | grep -E 'not found|undefined symbol'; then exit 1; fi
python3 - "$launcher" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
old=p.read_text()
marker="# WaveOS optional Lovely loader"
replacement=r"""  # WaveOS optional Lovely loader
  MOD_DIR="$GAMEDIR/saves/love/Balatro_pm/Mods"
  WAVE_HELPER=/mnt/mmc/MUOS/theme/sourapple/explorer/balatro
  if [ "$LAUNCH_GAME" = Balatro_pm ] && [ -r "$WAVE_HELPER/install-menu.py" ]; then
    python3 "$WAVE_HELPER/install-menu.py" || echo "Could not apply the WaveOS menu."
  fi
  while :; do
    if [ -r "$WAVE_HELPER/mods.py" ]; then
      python3 "$WAVE_HELPER/mods.py" apply || echo "Could not apply the selected mods."
    fi
    result=0
    if [ -r "$GAMEDIR/liblovely.so" ] && [ -d "$MOD_DIR/Steamodded" ]; then
      env LD_PRELOAD="$GAMEDIR/liblovely.so" LOVELY_MOD_DIR="$MOD_DIR" \
        LD_LIBRARY_PATH="$RUNTIME_DIR/libs.$DEVICE_ARCH:$LD_LIBRARY_PATH" \
        "$LOVE_BINARY" "$GAMEDIR/$LAUNCH_GAME" || result=$?
    else
      $LOVE_RUN "$LAUNCH_GAME" || result=$?
    fi
    [ "$result" -eq 86 ] || break
  done"""
if marker in old:
    start=old.index("  "+marker)
    end=old.index("\nelse\n", start)
    updated=old[:start]+replacement+old[end:]
else:
    original='  $LOVE_RUN "$LAUNCH_GAME"'
    assert old.count(original)==1
    updated=old.replace(original,replacement)
if updated != old:
    backup=p.with_suffix(".sh.before-waveos")
    if not backup.exists():
        backup.write_text(old)
    staged=p.with_suffix(".sh.wave-new")
    staged.write_text(updated)
    staged.chmod(0o755)
    staged.replace(p)
PY
if [ "$candidate" != "$port/liblovely.so" ]; then
    cp "$candidate" "$port/liblovely.so.new"
    mv "$port/liblovely.so.new" "$port/liblovely.so"
fi
printf '%s\n' "Lovely installed for Balatro. Mods take effect after a relaunch."
