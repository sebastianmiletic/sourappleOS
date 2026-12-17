"""SourApple's controller settings appearance, using native muOS controls."""

from configparser import ConfigParser
from io import StringIO
from pathlib import Path
import sys
from shutil import copy2

from PIL import Image, ImageDraw

MODULES = (
    "muxconfig", "muxsetting", "muxgeneral", "muxvisual", "muxtweakgen", "muxtweakadv",
    "muxcustom", "muxconnect", "muxnetwork", "muxnetscan", "muxnetprofile", "muxnetadv",
    "muxnetproxy", "muxbtcon", "muxbtall", "muxbtdev", "muxwebserv", "muxwebcode",
    "muxprofile", "muxcore", "muxcontrol", "muxremap", "muxpower", "muxstorage",
    "muxbackup", "muxlanguage", "muxhdmi", "muxrtc", "muxtimezone", "muxspace",
    "muxpasscfg", "muxdevice", "muxrgb", "muxrgbzone", "muxgov", "muxkiosk",
    "muxdanger", "muxtheme", "muxthemedown", "muxthemefilter", "muxlogo",
    "muxoverlay", "muxshader", "muxsoundfont", "muxapp", "muxappcon",
)

THEME = {
    "background": {"BACKGROUND": "101218"},
    "header": {"HEADER_HEIGHT": 57, "HEADER_BACKGROUND": "191C25", "HEADER_BACKGROUND_ALPHA": 0,
               "HEADER_TEXT": "ECEFF6", "HEADER_TEXT_ALPHA": 255, "HEADER_TEXT_ALIGN": 0,
               "PADDING_LEFT": 61, "PADDING_RIGHT": 26},
    "footer": {"FOOTER_HEIGHT": 42, "FOOTER_BACKGROUND": "101218", "FOOTER_BACKGROUND_ALPHA": 0,
               "FOOTER_TEXT": "A2AABD"},
    "date": {"DATETIME_TEXT": "C2C9D7", "PADDING_LEFT": 278},
    "status": {"PADDING_RIGHT": 26},
    "glyph": {"HEADER": 24},
    "battery": {"BATTERY_NORMAL": "DDE2EA", "BATTERY_ACTIVE": "85DBAA", "BATTERY_LOW": "F18C96"},
    "network": {"NETWORK_ACTIVE": "DDE2EA", "NETWORK_NORMAL": "747D8E"},
    "bluetooth": {"BLUETOOTH_ACTIVE": "DDE2EA", "BLUETOOTH_NORMAL": "747D8E"},
    "font": {"FONT_LIST_PAD_LEFT": 17, "FONT_LIST_PAD_RIGHT": 14},
    "list": {"LIST_DEFAULT_RADIUS": 10, "LIST_DEFAULT_BACKGROUND": "101218",
             "LIST_DEFAULT_BACKGROUND_ALPHA": 0, "LIST_DEFAULT_TEXT": "DDE2EA",
             "LIST_DEFAULT_GLYPH_RECOLOUR": "A2AABD", "LIST_DEFAULT_GLYPH_PAD_LEFT": 15,
             "LIST_DEFAULT_GLYPH_PAD_RIGHT": 14, "LIST_FOCUS_BACKGROUND": "333B4E",
             "LIST_FOCUS_GRADIENT_START": 255, "LIST_FOCUS_GRADIENT_STOP": 255,
             "LIST_FOCUS_TEXT": "ECEFF6", "LIST_FOCUS_INDICATOR_ALPHA": 0,
             "LIST_FOCUS_GLYPH_RECOLOUR": "ECEFF6", "LIST_DISABLED_TEXT": "747D8E"},
    "misc": {"CONTENT_PADDING_LEFT": 20, "CONTENT_PADDING_TOP": 5,
             "CONTENT_WIDTH": 600, "CONTENT_HEIGHT": 376,
             "CONTENT_ITEM_HEIGHT": 45, "CONTENT_ALIGNMENT": 0},
    "help": {"HELP_BACKGROUND": "191C25", "HELP_BORDER": "333B4E", "HELP_RADIUS": 14,
             "HELP_TITLE": "ECEFF6", "HELP_CONTENT": "DDE2EA"},
    "dialogue": {"DIALOGUE_BACKGROUND": "191C25", "DIALOGUE_BORDER": "333B4E",
                 "DIALOGUE_RADIUS_MAIN": 14, "DIALOGUE_RADIUS_SELECTED": 9,
                 "DIALOGUE_SELECTION": "333B4E", "DIALOGUE_SELECTION_ALPHA": 255,
                 "DIALOGUE_TITLE": "ECEFF6", "DIALOGUE_CONTENT": "DDE2EA", "DIALOGUE_OPTION": "ECEFF6"},
    "keyboard": {"OSK_BACKGROUND": "191C25", "OSK_BORDER": "333B4E", "OSK_RADIUS": 12,
                 "OSK_ITEM_BACKGROUND": "262B37", "OSK_ITEM_BACKGROUND_FOCUS": "AEB9D3",
                 "OSK_ITEM_RADIUS": 7, "OSK_TEXT": "ECEFF6", "OSK_TEXT_FOCUS": "101218"},
    "notification": {"MSG_BACKGROUND": "191C25", "MSG_BORDER": "333B4E", "MSG_RADIUS": 10},
    "bar": {"BAR_BACKGROUND": "191C25", "BAR_BORDER": "333B4E", "BAR_RADIUS": 10,
            "BAR_PROGRESS_BACKGROUND": "333B4E", "BAR_PROGRESS_ACTIVE_BACKGROUND": "AEB9D3",
            "BAR_PROGRESS_RADIUS": 7},
    "counter": {"COUNTER_ENABLED": 0},
}


def scheme():
    config = ConfigParser(interpolation=None)
    config.optionxform = str
    config.read(Path(__file__).with_name("settings-base.ini"))
    for section, values in THEME.items():
        if not config.has_section(section):
            config.add_section(section)
        for key, value in values.items():
            config[section][key] = str(value)
    output = StringIO()
    config.write(output)
    return output.getvalue()


def stage(theme):
    schemes = theme / "640x480/scheme"
    walls = theme / "640x480/image/wall"
    schemes.mkdir(parents=True, exist_ok=True)
    walls.mkdir(parents=True, exist_ok=True)
    shell = Image.new("RGB", (640, 480), "#101218")
    draw = ImageDraw.Draw(shell)
    draw.rounded_rectangle((12, 7, 627, 49), 13, fill="#191c25")
    draw.line((20, 436, 620, 436), fill="#2f3442")
    mark = Image.open(Path(__file__).resolve().parents[1] / "assets/sourapple-mark.png").convert("L")
    mask = mark.point(lambda p: 255 if p >= 190 else 0)
    mask = mask.crop(mask.getbbox())
    mask.thumbnail((27, 30), Image.Resampling.NEAREST)
    shell.paste("#eceff6", (26, (56 - mask.height) // 2), mask)
    glyph = theme / "640x480/glyph/muxconfig"
    glyph.mkdir(parents=True, exist_ok=True)
    copy2(Path(__file__).with_name("settings-lock.svg"), glyph / "lock.svg")
    copy2(Path(__file__).with_name("settings-updates.svg"), glyph / "updates.svg")
    content = scheme()
    for module in MODULES:
        (schemes / f"{module}.ini").write_text(content)
        shell.save(walls / f"{module}.png")


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
