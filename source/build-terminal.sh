#!/usr/bin/env bash
set -euo pipefail
project=$(cd "$(dirname "$0")" && pwd)
frontend=${1:?Pass the muOS frontend checkout}
libs=${2:?Pass the directory containing ARM64 muOS and SDL shared libraries}
test "$(git -C "$frontend" rev-parse HEAD)" = 876f00d5499a2f6a5e76e52c2b711b478980feb2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$frontend/terminal/." "$work/"
python3 - "$work" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1])
main = root / "main.c"
source = main.read_text()
source = source.replace("static volatile sig_atomic_t terminate_requested = 0;",
                        """static volatile sig_atomic_t terminate_requested = 0;
static volatile sig_atomic_t sidebar_menu_pending = 0;

static void request_sidebar_menu(int signal_number) {
    (void) signal_number;
    sidebar_menu_pending = 1;
}""")
source = source.replace("if (edge & BIT(mux_input_menu)) {", "if (sidebar_menu_pending) {\n        sidebar_menu_pending = 0;")
source = source.replace("int running = 1;", "signal(SIGUSR1, request_sidebar_menu);\n    int running = 1;")
source = source.replace("        const int keyboard = osk_is_visible();",
                        "        const int keyboard = osk_is_visible();\n"
                        "        const int full_screen = !keyboard && vt_using_alt_screen();")
source = source.replace(
    "        if (edge & (BIT(mux_input_a) | BIT(mux_input_l3)))\n",
    """        if (full_screen && (edge & BIT(mux_input_x))) input_write("/", 1);
        if (full_screen && (edge & (BIT(mux_input_a) | BIT(mux_input_l3)))) input_write("\\r", 1);
        else if (edge & (BIT(mux_input_a) | BIT(mux_input_l3)))
""",
)
source = source.replace(
    "        if (edge & BIT(mux_input_b))\n            osk_apply_action(",
    "        if (full_screen && (edge & BIT(mux_input_b))) input_write(\"\\x1B\", 1);\n"
    "        else if (edge & BIT(mux_input_b))\n            osk_apply_action(",
)
for button, page in (("l2", 5), ("r2", 6)):
    source = source.replace(
        f"        if (edge & BIT(mux_input_{button}))\n",
        f'        if (full_screen && (edge & BIT(mux_input_{button}))) input_write("\\x1B[{page}~", 4);\n'
        f"        else if (edge & BIT(mux_input_{button}))\n",
    )
source = source.replace("    int running = 1;", "    int pty_viewport_rows = 0;\n    int running = 1;")
source = source.replace(
    "        if (visible_rows < 1) visible_rows = 1;",
    """        if (visible_rows < 1) visible_rows = 1;

        /* Let fullscreen programs place their prompt above the opaque keyboard. */
        const int app_rows = vt_using_alt_screen() ? visible_rows : terminal_rows;
        if (pty_fd >= 0 && (app_rows != pty_viewport_rows || change == MENU_CHANGE_FONT)) {
            const struct winsize viewport = {
                .ws_row = (unsigned short) app_rows,
                .ws_col = (unsigned short) terminal_columns,
            };
            if (ioctl(pty_fd, TIOCSWINSZ, &viewport) == 0) pty_viewport_rows = app_rows;
        }
""".rstrip(),
)
main.write_text(source)
input_file = root / "input.c"
source = input_file.read_text()
start = source.index("            if (event->key.keysym.sym == SDLK_MENU) {")
end = source.index("            } else if (osk_is_visible()", start)
input_file.write_text(source[:start] + "            if (event->key.keysym.sym == SDLK_MENU) break;\n"
                      + source[end:].replace("            } else if (osk_is_visible()", "            if (osk_is_visible()", 1))
osk = root / "osk.c"
source = osk.read_text()
original = "osk_state = (osk_state + 1) % OSK_NUM_STATES;"
assert source.count(original) == 1
osk.write_text(source.replace(original, "osk_state = osk_visible ? OSK_STATE_HIDDEN : OSK_STATE_BOTTOM_OPAQUE;"))
PY
zig=${ZIG:-zig}
sdl=${SDL_INCLUDE:-/opt/homebrew/include}
"$zig" cc -target aarch64-linux-gnu.2.36 -mcpu=cortex_a53 -D_GNU_SOURCE -DTEST_IMAGE=0 \
    -DLV_CONF_INCLUDE_SIMPLE -O2 \
    -I"$frontend" -I"$frontend/common" -I"$frontend/module" -I"$frontend/module/ui" \
    -I"$frontend/vendor" -I"$frontend/vendor/lvgl" -I"$project/include" -I"$sdl" -I"$sdl/SDL2" \
    "$work"/*.c -Wl,--allow-shlib-undefined -Wl,-rpath,/opt/muos/frontend/lib \
    -L"$libs" -lui -lmuxcom -lmuxmod -lplutosvg \
    -l:libSDL2-2.0.so.0 -l:libSDL2_ttf-2.0.so.0 -l:libSDL2_image-2.0.so.0 \
    -lutil -lm -o "$project/sourapple-muxterm"
