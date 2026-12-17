"""Apply handheld UI and startup fixes to the pinned OpenBuckshotRoulette checkout."""

from pathlib import Path
from shutil import copy2
import sys

local = Path(__file__).resolve().parent
game = Path(sys.argv[1])

def replace(path, old, new):
    source = game / path
    text = source.read_text()
    if new in text:
        return
    if old not in text:
        raise ValueError(f"Expected source changed: {path}")
    source.write_text(text.replace(old, new))

# The scenes use a 960×540 logical canvas. Downscaling the logical size clips fixed-position controls.
replace("project.godot", "window/size/viewport_width=640", "window/size/viewport_width=960")
replace("project.godot", "window/size/viewport_height=360", "window/size/viewport_height=540")
replace("project.godot", 'window/stretch/mode="viewport"', 'window/stretch/mode="canvas_items"')
replace("project.godot", 'window/stretch/aspect="expand"', 'window/stretch/aspect="keep"')
replace("scripts/OptionsManager.gd", "TranslationServer.set_locale(setting_language)",
        "TranslationServer.set_locale(setting_language.to_upper())")
replace("scripts/MenuManager.gd",
        "if !DebugTools.DEBUG_TOOLS_ENABLED or !DebugTools.SKIP_SPLASH_ANIM: await GlobalVariables.tree.create_timer(2, false).timeout",
        "await GlobalVariables.tree.create_timer(.35, false).timeout")
copy2(local / "label_fps.gd", game / "debug_tools/label_fps.gd")

# Keep the original lobby and its real network handlers, removing the long cinematic blocker.
replace("scripts/MenuManager.gd", 'print("changing scene to: lobby")',
        'GlobalVariables.running_short_intro_in_lobby_scene = true\n\tprint("changing scene to: lobby")')
replace("multiplayer/scripts/global scripts/MP_LobbyUI.gd",
        'animator_intro.play("short intro")\n\tspeaker_music.play()\n\tawait GlobalVariables.tree.create_timer(2.5, false).timeout',
        'animator_intro.play("short intro")\n\tanimator_intro.advance(animator_intro.get_animation("short intro").length)\n\tviewblocker_main.hide()\n\tspeaker_music.play()')
replace("multiplayer/scripts/mp_lobby.gd",
        '\tvhs_bleed.show()\n\tvhs_grain.show()',
        '\tvhs_bleed.hide()\n\tvhs_grain.hide()\n\tfor light in find_children("*", "Light3D", true, false):\n\t\tlight.shadow_enabled = false\n\t$SubViewport.size = Vector2i(192, 108)')
replace("scripts/main.gd", "club_light_underside_club_us.shadow_enabled = true",
        "club_light_underside_club_us.shadow_enabled = false")
