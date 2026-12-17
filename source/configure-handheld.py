"""Apply reversible, hardware-specific launch and layout settings."""

import json
from pathlib import Path
import re
from shutil import copy2

backup = Path("/mnt/mmc/MUOS/development/before-sourapple")
backup.mkdir(parents=True, exist_ok=True)


def update(path, content):
    if content == path.read_text():
        return
    original = backup / str(path).lstrip("/").replace("/", "_")
    if not original.exists():
        copy2(path, original)
    candidate = path.with_suffix(path.suffix + ".sour-new")
    candidate.write_text(content)
    candidate.chmod(path.stat().st_mode & 0o777)
    candidate.replace(path)


# Migrate installed scripts left by earlier packages after moving the theme.
root = Path("/mnt/mmc/MUOS/theme/sourapple")
for legacy_path in (
    Path("/opt/muos/script/var/boot.sh"),
    Path("/opt/muos/script/mux/hotkey.sh"),
    *Path("/opt/muos/script/launch").glob("*.sh"),
    Path("/opt/muos/share/emulator/drastic-trngaje/launch.sh"),
    Path("/mnt/mmc/ROMS/PORTS/Balatro.sh"),
    root / "explorer/run.sh",
):
    if legacy_path.is_file():
        text = legacy_path.read_text()
        text = text.replace("/theme/mugar/", "/theme/sourapple/")
        text = text.replace('theme/active)" != mugar', 'theme/active)" != sourapple')
        update(legacy_path, text)

active = Path("/opt/muos/config/theme/active")
if root.is_dir() and active.is_file() and active.read_text().strip() == "mugar":
    update(active, "sourapple")

youtube = Path("/mnt/mmc/MUOS/application/YouTube")
if (youtube / "mux_launch.sh").is_file() and (root / "explorer/home_pins.py").is_file():
    import sys
    sys.path.insert(0, str(root / "explorer"))
    import home_pins

    youtube_pin = root / "home-slide/.youtube-pin"
    if not youtube_pin.exists():
        pins = home_pins.records()
        order = home_pins.order_values(home_pins.layout(), pins)
        if not any(kind == "app" and path == youtube for kind, path, _ in pins.values()):
            try:
                home_pins.toggle("app", youtube, "YouTube")
            except ValueError:
                pass  # The existing pin slots are all occupied.
            else:
                youtube_pin.touch()
        else:
            youtube_pin.touch()

# muOS's DVD screensaver uses the theme's 640x480/image/screensaver.png asset.
saver_type = Path("/opt/muos/config/settings/power/saver_type")
if saver_type.is_file():
    update(saver_type, "1\n")

# The saver dims the display while local music continues playing.
idle_mute = Path("/opt/muos/config/settings/power/idle_mute")
if idle_mute.is_file():
    update(idle_mute, "0\n")

drastic = Path("/opt/muos/share/emulator/drastic-trngaje")
layout = drastic / "resources/bg/640x480/layout.json"
settings = drastic / "resources/settings.json"
if layout.exists() and settings.exists():
    layouts = json.loads(re.sub(r",\s*([}\]])", r"\1", layout.read_text()))["layout"]
    single = next(row for row in layouts if row["screen0_w"] == 0 and
                  (row["screen1_w"], row["screen1_h"]) == (640, 480))
    try:
        fields = json.loads(settings.read_text())
        restore_settings = False
    except json.JSONDecodeError:
        saved_settings = Path("/mnt/mmc/MUOS/development/drastic-before-sourapple-single-screen.json")
        if not saved_settings.is_file():
            raise
        fields = json.loads(saved_settings.read_text())
        restore_settings = True
    if restore_settings or fields.get("mode") != single["index"]:
        fields["mode"] = single["index"]
        update(settings, json.dumps(fields, indent=2) + "\n")

panel = Path("/mnt/mmc/MUOS/theme/sourapple/explorer/game-panel.py")
for path, title, start in (
    (Path("/opt/muos/script/launch/ext-ppsspp.sh"), "PPSSPP", './PPSSPP --pause-menu-exit "$FILE"'),
    (drastic / "launch.sh", "Nintendo DS", './drastic "$1"'),
):
    if path.is_file() and panel.is_file():
        original = path.read_text()
        command = f'python3 "{panel}" "{title}" {start}'
        if command not in original and original.splitlines().count(start) == 1:
            update(path, original.replace("\n" + start + "\n", "\n" + command + "\n", 1))

# Preserve controller bindings while giving the sidebar dedicated PSP commands.
psp_controls = Path("/opt/muos/share/emulator/ppsspp/.config/ppsspp/PSP/SYSTEM/controls.ini")
if psp_controls.is_file():
    original = psp_controls.read_text()
    shortcuts = {"Save State": "1-132", "Load State": "1-133", "Next Slot": "1-134",
                 "Exit App": "1-142"}
    for name, binding in shortcuts.items():
        pattern = rf"(?m)^({re.escape(name)}[ \t]*=[ \t]*)([^\r\n]*)$"
        match = re.search(pattern, original)
        if not match:
            original = original.rstrip("\r\n") + f"\n{name} = {binding}\n"
        elif binding not in match[2].split(","):
            previous = match[2].rstrip()
            original = original[:match.start(2)] + (previous + "," if previous else "") + binding + original[match.end(2):]
    update(psp_controls, original)

# The sidebar owns quit confirmation. Keep PPSSPP's normal exit and save handling.
if psp_controls.parent.is_dir():
    for config in psp_controls.parent.glob("*ppsspp.ini"):
        update(config, re.sub(r"(?m)^(AskForExitConfirmationAfterSeconds[ \t]*=[ \t]*)[^\r\n]*",
                              r"\g<1>0", config.read_text()))

# Pickles has a separate launcher for each special-purpose core. Keep its
# arguments, environment and normal save/exit handling intact.
for path in sorted(Path("/opt/muos/script/launch").glob("mu-*.sh")):
    if not panel.is_file():
        break
    original = path.read_text()
    command = f'python3 "{panel}" "Pickles"'
    native = r"(?m)^([\t ]*)(/opt/muos/frontend/(?:module/)?muxretro)(?=\s)"
    update(path, re.sub(native, lambda line: f"{line[1]}{command} {line[2]}", original))

homebrew = Path("/mnt/mmc/ROMS/PSP/Minecraft PSP/EBOOT.PBP")
psp = Path("/opt/muos/share/info/content/PSP")
assignment = psp / homebrew.parent.name / "core.cfg"
if homebrew.is_file() and (psp / "core.cfg").exists() and not assignment.exists():
    assignment.parent.mkdir(parents=True, exist_ok=True)
    copy2(psp / "core.cfg", assignment)

# muxfrontend can switch from Home into native modules without relaunching.
# Wrap the native process once and let Home handle its own shortcuts.
boot = Path("/opt/muos/script/var/boot.sh")
if boot.is_file() and panel.is_file():
    original = boot.read_text()
    check = '[ -r /opt/muos/frontend/custom/libmugar-launch.so ] &&'
    active_check = '[ "$(GET_VAR config theme/active)" = sourapple ] &&'
    if active_check not in original:
        original = original.replace(check, check + "\n\t\t" + active_check, 1)
        update(boot, original)
    native = r'(?m)^([ \t]*)("(?:/opt/muos/frontend/(?:module/)?|\$MUOS_FRONTEND_DIR/)\$MODULE" "\$@")$'
    def wrap_native(match):
        indent, invoke = match.groups()
        return (
            f'{indent}if command -v RUN_SOUR_PANEL >/dev/null 2>&1 && [ "$MODULE" = muxfrontend ]; then\n'
            f'{indent}\tRUN_SOUR_PANEL "muOS menu" {invoke}\n'
            f'{indent}else\n{indent}\t{invoke}\n{indent}fi'
        )
    if 'RUN_SOUR_PANEL "muOS menu"' not in original:
        update(boot, re.sub(native, wrap_native, original, count=1))

if boot.is_file() and panel.is_file():
    original = boot.read_text()
    preloaded = (r'(?m)^([ \t]*)LD_PRELOAD=(/opt/muos/frontend/custom/libmugar-launch\.so) '
                 + re.escape(chr(92)) + r'\n[ \t]*("[^"\n]+/\$MODULE" "\$@") \|\|$')
    def wrap_preloaded(match):
        indent, library, invoke = match.groups()
        return (
            f'{indent}if command -v RUN_SOUR_PANEL >/dev/null 2>&1; then\n'
            f'{indent}\tRUN_SOUR_PANEL "muOS menu" env LD_PRELOAD={library} {invoke}\n'
            f'{indent}else\n{indent}\tenv LD_PRELOAD={library} {invoke}\n{indent}fi ||'
        )
    update(boot, re.sub(preloaded, wrap_preloaded, original, count=1))

# Delay the stock suspend by one gesture window. Route double-press through
# the firmware's own idle display so the active renderer owns the screen.
hotkey = Path("/opt/muos/script/mux/hotkey.sh")
if hotkey.is_file():
    original = hotkey.read_text()
    short = "\t\tSLEEP_SHORT | SLEEP_LONG) SLEEP ;;"
    gesture = """		SLEEP_SHORT)
			if [ "$(GET_VAR config theme/active)" != sourapple ]; then
				SLEEP
			elif [ -n "${SOUR_POWER_PENDING:-}" ]; then
				SOUR_POWER_PENDING=
				IS_NORMAL_MODE && IS_HANDHELD_MODE && DISPLAY_IDLE
			else
				SOUR_POWER_SERIAL=$((${SOUR_POWER_SERIAL:-0} + 1))
				SOUR_POWER_PENDING="$SOUR_POWER_SERIAL"
				(sleep .42; printf 'SOUR_SLEEP_%s\\n' "$SOUR_POWER_SERIAL" >&3) &
			fi
			;;
		SOUR_SLEEP_*)
			if [ "${1#SOUR_SLEEP_}" = "${SOUR_POWER_PENDING:-}" ]; then
				SOUR_POWER_PENDING=
				SLEEP
			fi
			;;
		SLEEP_LONG) SOUR_POWER_PENDING=; SLEEP ;;"""
    if original.count(short) == 1:
        update(hotkey, original.replace(short, gesture))

# A manually entered saver does not set muhotkey's internal idle timer.
# Accept an explicit wake from the controller monitor and from the power key.
if hotkey.is_file():
    original = hotkey.read_text()
    if "SOUR_SAVER_WAKE)" not in original:
        original = original.replace(
            '\t\tIDLE_ACTIVE) IS_NORMAL_MODE && IS_HANDHELD_MODE && DISPLAY_ACTIVE ;;',
            """        IDLE_ACTIVE | SOUR_SAVER_WAKE)
            rm -f /run/sourapple-manual-saver
            if [ -e "$IS_IDLE" ]; then
                IS_NORMAL_MODE && IS_HANDHELD_MODE && DISPLAY_ACTIVE
            fi
            ;;""", 1)
        original = original.replace(
            '\t\tSLEEP_SHORT)\n\t\t\tif [ "$(GET_VAR config theme/active)" != sourapple ]; then',
            """        SLEEP_SHORT)
            if [ -e /run/sourapple-manual-saver ]; then
                rm -f /run/sourapple-manual-saver
                IS_NORMAL_MODE && IS_HANDHELD_MODE && DISPLAY_ACTIVE
            elif [ "$(GET_VAR config theme/active)" != sourapple ]; then""", 1)
        original = original.replace(
            '\t\t\t\tSOUR_POWER_PENDING=\n\t\t\t\tIS_NORMAL_MODE && IS_HANDHELD_MODE && DISPLAY_IDLE',
            """                SOUR_POWER_PENDING=
                if IS_NORMAL_MODE && IS_HANDHELD_MODE; then
                    : >/run/sourapple-manual-saver
                    DISPLAY_IDLE
                fi""", 1)
        update(hotkey, original)

if hotkey.is_file():
    original = hotkey.read_text()
    saver_check = 'if [ -e /run/sourapple-manual-saver ]; then'
    wake_check = ('if [ -e /run/sourapple-manual-saver ] || '
                  '{ [ "$(GET_VAR config theme/active)" = sourapple ] && [ -e "$IS_IDLE" ]; }; then')
    update(hotkey, original.replace(saver_check, wake_check, 1))

# The screensaver only dims the display. Sleep resumes through suspend.sh.
display_script = Path("/opt/muos/script/var/display.sh")
if display_script.is_file():
    original = display_script.read_text()
    anchor = "DISPLAY_ACTIVE() {\n"
    if "SOURAPPLE_LOCK_WAKE() {" not in original and original.count(anchor) == 1:
        lock_hook = '''SOURAPPLE_LOCK_WAKE() {
    [ -s /opt/muos/config/sourapple/lock.json ] || return 0
    [ "$(GET_VAR config theme/active)" = sourapple ] || return 0
    [ -r /mnt/mmc/MUOS/theme/sourapple/explorer/lockscreen.py ] || return 0
    if command -v IN_SAFE_MODE >/dev/null 2>&1 && IN_SAFE_MODE; then return 0; fi
    SOUR_LOCK_PID=
    [ ! -r /run/sourapple-lock.ready ] || SOUR_LOCK_PID=$(cat /run/sourapple-lock.ready)
    if [ -n "$SOUR_LOCK_PID" ] && kill -0 "$SOUR_LOCK_PID" 2>/dev/null; then return 0; fi
    rm -f /run/sourapple-lock.ready
    setsid -f /usr/bin/python3 /mnt/mmc/MUOS/theme/sourapple/explorer/lockscreen.py --wake \\
        </dev/null >/run/sourapple-lock.log 2>&1
    SOUR_LOCK_WAIT=0
    while [ ! -e /run/sourapple-lock.ready ] && [ "$SOUR_LOCK_WAIT" -lt 30 ]; do
        sleep .05
        SOUR_LOCK_WAIT=$((SOUR_LOCK_WAIT + 1))
    done
}

'''
        original = original.replace(anchor, lock_hook + anchor, 1)
    original = original.replace(anchor + '\t[ ! -e "$IS_IDLE" ] || SOURAPPLE_LOCK_WAKE\n', anchor, 1)
    update(display_script, original)
suspend_script = Path("/opt/muos/script/system/suspend.sh")
if suspend_script.is_file():
    original = suspend_script.read_text()
    anchor = '\tE_BRIGHT="$DEFAULT_BRIGHTNESS"\n'
    if "&& SOURAPPLE_LOCK_WAKE\n" not in original and original.count(anchor) == 1:
        update(suspend_script, original.replace(anchor,
               "\tcommand -v SOURAPPLE_LOCK_WAKE >/dev/null 2>&1 && SOURAPPLE_LOCK_WAKE\n" + anchor, 1))

# Keep the shared Realtek radio awake at Bluetooth startup, including on boot
# and resume without Wi-Fi. The stock Wi-Fi keepalive only does this online.
bluetooth_init = Path("/opt/muos/script/init/S75bluetooth.sh")
if bluetooth_init.is_file():
    original = bluetooth_init.read_text()
    anchor = '\t\t\trfkill unblock bluetooth 2>/dev/null\n'
    if "# SourApple offline Bluetooth" not in original and original.count(anchor) == 1:
        update(bluetooth_init, original.replace(anchor, '''			# SourApple offline Bluetooth
			case "$BOARD_NAME:$NET_NAME" in
				rg35xx-pro:8821cs)
					RADIO_POWER=/sys/module/8821cs/parameters/rtw_power_mgnt
					[ ! -w "$RADIO_POWER" ] || printf '0\\n' >"$RADIO_POWER"
					;;
			esac
''' + anchor, 1))

# The RG35XX Pro's stock splash tool can fail to flush the shutdown frame.
halt = Path("/opt/muos/script/system/halt.sh")
if halt.is_file():
    original = halt.read_text()
    anchor = "DRAW_SPLASH() {\n"
    if "# SourApple power artwork" not in original and original.count(anchor) == 1:
        hook = '''\t# SourApple power artwork
\tif [ "$(GET_VAR config theme/active)" = sourapple ] &&
\t\t[ "$(GET_VAR device board/name)" = rg35xx-pro ] &&
\t\t/usr/bin/python3 /mnt/mmc/MUOS/theme/sourapple/explorer/power_splash.py "$SPLASH_ROLE"; then
\t\treturn 0
\tfi
'''
        update(halt, original.replace(anchor, anchor + hook, 1))

# muOS runs WirePlumber as a system service without a logind session.
for bluez_conf in (
    Path("/opt/muos/share/conf/rootfs/bluetooth.lua"),
    Path("/usr/share/wireplumber/bluetooth.lua.d/50-bluez-config.lua"),
):
    if bluez_conf.is_file():
        update(bluez_conf, bluez_conf.read_text().replace('["with-logind"] = true', '["with-logind"] = false'))

# The physical buttons and sidebar share the stock volume lock and output routing.
audio = Path("/opt/muos/script/device/audio.sh")
if audio.is_file():
    original = audio.read_text()
    # The stock helper's second argument is "unmute", not "is muted".
    original = original.replace('		MUTED=${STATE#* }\n', '').replace('		MUTED=1\n', '')
    original = original.replace('SET_CURRENT $((CUR + $1)) "$MUTED"', 'SET_CURRENT "$((CUR + $1))" 0')
    if "# SourApple volume notification" not in original:
        anchor = 'case "$1" in\n'
        notification = """# SourApple volume notification
SOUR_VOLUME_NOTICE() {
    [ "$(GET_VAR config theme/active)" = sourapple ] || return 0
    SOUR_STATE=$(GET_STATE)
    [ -n "$SOUR_STATE" ] || return 0
    printf '%s\\n' "$SOUR_STATE" >/run/sourapple-volume.next
    mv -f /run/sourapple-volume.next /run/sourapple-volume
}
"""
        cases = """case "$1" in
    SOUR_U) INC=5; STEP_CURRENT "$INC"; SOUR_VOLUME_NOTICE ;;
    SOUR_D) INC=5; STEP_CURRENT "-$INC"; SOUR_VOLUME_NOTICE ;;
    SOUR_MUTE)
        wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle
        SOUR_VOLUME_NOTICE
        ;;
"""
        original = original.replace(anchor, notification + cases, 1)
        original = original.replace('U) STEP_CURRENT "$INC" ;;', 'U) STEP_CURRENT "$INC"; SOUR_VOLUME_NOTICE ;;', 1)
        original = original.replace('D) STEP_CURRENT "-$INC" ;;', 'D) STEP_CURRENT "-$INC"; SOUR_VOLUME_NOTICE ;;', 1)
    update(audio, original)

# Keep the stock launcher as a fallback when SourApple is disabled.
modules = Path("/opt/muos/script/device/module.sh")
if modules.is_file():
    original = modules.read_text()
    if "SOURAPPLE_INPUT()" not in original:
        newline = original.index("\n")
        selector = """
SOURAPPLE_INPUT() {
    binary=/opt/muos/frontend/muinput
    custom=/opt/muos/frontend/custom/muinput
    if [ "$(cat /opt/muos/config/theme/active 2>/dev/null)" = sourapple ] && [ -x "$custom" ]; then
        binary=$custom
    fi
    exec "$binary"
}
"""
        original = original.replace("/opt/muos/frontend/muinput &", "SOURAPPLE_INPUT &")
        update(modules, original[:newline + 1] + selector + original[newline + 1:])

def set_ini_values(contents, section, values):
    header = re.search(rf"(?m)^\[{re.escape(section)}\][ \t]*$", contents)
    if not header:
        contents = contents.rstrip() + f"\n\n[{section}]\n"
        return contents + "".join(f"{key} = {value}\n" for key, value in values.items())
    start = header.end()
    following = re.search(r"(?m)^\[", contents[start:])
    end = start + following.start() if following else len(contents)
    existing = contents[start:end]
    for key, value in values.items():
        option = rf"(?m)^({re.escape(key)}[ \t]*=[ \t]*).*$"
        existing, count = re.subn(option, lambda match: match[1] + value, existing)
        if not count:
            existing = existing.rstrip() + f"\n{key} = {value}\n"
    return contents[:start] + existing + contents[end:]


def configure_bluetooth_policy():
    bluetooth_config = Path("/opt/muos/share/conf/bluetooth.conf")
    if bluetooth_config.is_file():
        update(bluetooth_config, set_ini_values(bluetooth_config.read_text(), "Policy", {
            "ReconnectAttempts": "4",
            "ReconnectIntervals": "1,2,4,8",
        }))

    monitor = Path("/opt/muos/script/mux/bt_monitor.sh")
    if monitor.is_file():
        contents = monitor.read_text()
        reset = '\tIS_AUDIO_DEVICE "$MAC" && "$SCRIPT_DIR/audio_sink.sh" set-builtin >/dev/null 2>&1 &'
        guard = '\tif [ "$(cat /opt/muos/config/theme/active 2>/dev/null)" != sourapple ]; then\n'
        if "# SourApple Bluetooth route recovery" not in contents and reset in contents:
            update(monitor, contents.replace(reset, '\t# SourApple Bluetooth route recovery\n' + guard +
                                             '\t' + reset + '\n\tfi', 1))


configure_bluetooth_policy()


# US and European releases share the same performance settings. Keep other
# per-game settings and memory-stick data intact.
if psp_controls.parent.is_dir():
    for game_id in ("ULUS10449", "ULES01355"):
        profile = psp_controls.parent / f"{game_id}_ppsspp.ini"
        if not profile.exists():
            profile.touch()
        contents = set_ini_values(profile.read_text(), "General", {
            "CacheFullIsoInRam": "False",
            "RewindSnapshotInterval": "0",
            "AskForExitConfirmationAfterSeconds": "0",
        })
        contents = set_ini_values(contents, "Graphics", {
            "InternalResolution": "1",
            "FrameSkip": "1",
            "FrameSkipType": "0",
            "AutoFrameSkip": "False",
            "TexScalingLevel": "1",
            "TexDeposterize": "False",
            "AnisotropyLevel": "0",
        })
        update(profile, contents)

# Keep muOS's service lifecycle while using the handset's local Wi-Fi link status.
keepalive = Path("/opt/muos/script/web/keepalive.sh")
if keepalive.is_file():
    original = keepalive.read_text()
    if "# SourApple Wi-Fi link monitor" not in original and original.startswith("#!/bin/sh\n"):
        hook = """# SourApple Wi-Fi link monitor
. /opt/muos/script/var/config.sh
if [ "$(GET_VAR device board/name)" = rg35xx-pro ] &&
   [ -x /mnt/mmc/MUOS/theme/sourapple/explorer/wifi-keepalive.sh ]; then
    . /mnt/mmc/MUOS/theme/sourapple/explorer/wifi-keepalive.sh
    exit 0
fi
"""
        update(keepalive, original.replace("#!/bin/sh\n", "#!/bin/sh\n\n" + hook, 1))

if suspend_script.is_file():
    original = suspend_script.read_text()
    stop = '\t\t/opt/muos/script/init/async/S02network.sh stop\n'
    start = '\t\t/opt/muos/script/init/async/S02network.sh start &\n'
    if "SOURAPPLE_WAKE_PROFILE=" not in original and original.count(stop) == original.count(start) == 1:
        original = original.replace(stop, '\t\tSOURAPPLE_WAKE_PROFILE=$(GET_VAR config network/active)\n' + stop, 1)
        original = original.replace(start, '''\t\tif [ "$BOARD_NAME" = rg35xx-pro ] && [ -n "${SOURAPPLE_WAKE_PROFILE:-}" ]; then
\t\t\t/opt/muos/script/init/async/S02network.sh connect "$SOURAPPLE_WAKE_PROFILE" &
\t\telse
\t\t\t/opt/muos/script/init/async/S02network.sh start &
\t\tfi
''', 1)
        update(suspend_script, original)

# Let the firmware own link setup, DHCP, connection status and auto-connect.
# The enterprise credentials are in a separate root-only config fragment.
network_script = Path("/opt/muos/script/init/async/S02network.sh")
if network_script.is_file():
    original = network_script.read_text()
    if "# SourApple detnsw enterprise" not in original:
        start = original.index("WIFI_CONFIG() {")
        end = original.index("\n}", start)
        section = original[start:end]
        auth = '\tif [ -n "$PASS" ]; then\n\t\tNET_STATUS "AUTHENTICATING"\n\t\t/opt/muos/script/web/password.sh'
        replacement = '''	# SourApple detnsw enterprise
	SOURAPPLE_EAP=/opt/muos/config/network/detnsw.eap
	if [ "$SSID" = detnsw ] && [ -s "$SOURAPPLE_EAP" ]; then
		PASS=enterprise
		(umask 077; cat "$SOURAPPLE_EAP" >"$WPA_CONFIG") || return 1
	fi

	if [ -n "$PASS" ]; then
		NET_STATUS "AUTHENTICATING"
		if [ "$SSID" != detnsw ] || [ ! -s "$SOURAPPLE_EAP" ]; then
			/opt/muos/script/web/password.sh
		fi'''
        if section.count(auth) != 1:
            raise RuntimeError("Could not identify the native Wi-Fi authentication path")
        original = original[:start] + section.replace(auth, replacement) + original[end:]
        original = original.replace('APPEND_WPA_PROFILE() {\n', '''APPEND_WPA_PROFILE() {
	if [ "$1" = detnsw ]; then
		[ -s /opt/muos/config/network/detnsw.eap ] || return 1
		cat /opt/muos/config/network/detnsw.eap >>"$WPA_CONFIG"
		return $?
	fi
''', 1)
        update(network_script, original)
