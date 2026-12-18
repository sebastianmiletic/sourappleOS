import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path


# The controller editor imports the on-device SDL binding; tests only exercise its state model.
fake_display = types.ModuleType("display")
fake_display.battery = lambda: 62
sys.modules.setdefault("display", fake_display)

MODULE_PATH = Path(__file__).resolve().parents[1] / "source/explorer/customize.py"
sys.path.insert(0, str(MODULE_PATH.parent))
spec = importlib.util.spec_from_file_location("sourapple_customize", MODULE_PATH)
customize = importlib.util.module_from_spec(spec)
spec.loader.exec_module(customize)


class HomeCustomizeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / "home-slide"
        (self.home / "wallpapers").mkdir(parents=True)
        import home_pins
        self.original_home = home_pins.HOME
        home_pins.HOME = customize.HOME = self.home
        customize.EDITOR_FOCUS = Path(self.temp.name) / "focus"

    def tearDown(self):
        import home_pins
        home_pins.HOME = self.original_home
        self.temp.cleanup()

    def editor(self):
        return customize.Customize(object())

    def test_multiple_header_items_and_unique_regions(self):
        editor = self.editor()
        editor.header_slot = 0
        editor.set_icon(2)
        self.assertEqual(editor.header[0], [7, 2])
        editor.header_slot = 1
        editor.set_icon(2)
        self.assertEqual(editor.header[0], [7])
        self.assertEqual(editor.header[1], [1, 2])

    def test_clear_region_and_four_item_limit(self):
        editor = self.editor()
        editor.header_slot = 1
        editor.set_icon(0)
        self.assertEqual(editor.header[1], [])
        editor.header[1] = [1, 2, 3, 4]
        editor.set_icon(5)
        self.assertEqual(editor.header[1], [1, 2, 3, 4])
        self.assertIn("four", editor.message)

    def test_legacy_header_layout_is_migrated(self):
        (self.home / "layout.txt").write_text(
            "version 2\norder 0 1 2\nwall -\nstyle 1\nfont 2\nheader 7 1 8\n"
        )
        editor = self.editor()
        self.assertTrue(editor.header_custom)
        self.assertEqual(editor.header, [[7], [1], [8]])
        self.assertEqual(editor.font, 2)
        self.assertEqual(editor.style, 1)

    def test_save_persists_multi_header_and_font_size(self):
        editor = self.editor()
        editor.header_slot = 0
        editor.set_icon(2)
        editor.font = 3
        editor.font_size = 20
        self.assertTrue(editor.save())
        saved = (self.home / "layout.txt").read_text()
        self.assertIn("version 4\n", saved)
        self.assertIn("font 3\nfont_size 20\n", saved)
        self.assertIn("header-left 7 2\n", saved)
        self.assertIn("header-center 1\n", saved)
        self.assertIn("header-right 8\n", saved)

    def test_each_icon_look_is_selectable_and_persists(self):
        for style in customize.ICON_LOOKS:
            editor = self.editor()
            editor.popup = "Tile style"
            editor.choice = style
            editor.handle_popup("select")
            self.assertTrue(editor.save())
            self.assertEqual(self.editor().style, style)

    def test_old_default_header_and_active_tile_match_home(self):
        (self.home / "layout.txt").write_text(
            "version 2\norder 2 0 1 3 9 5 6 7 8\nwall -\ncolor 152e46\nstyle 2\nfont 2\nheader -1 -1 -1\n"
        )
        customize.EDITOR_FOCUS.write_text("0")
        editor = self.editor()
        self.assertEqual(editor.header_values(), [[7], [1], [8]])
        self.assertEqual(editor.tile, 1)
        self.assertEqual(editor.color, "152e46")
        self.assertTrue(editor.save())
        self.assertIn("color 152e46\n", (self.home / "layout.txt").read_text())

    def test_wifi_picker_is_multi_select(self):
        editor = self.editor()
        editor.header_slot = 0
        editor.popup = "Header"
        editor.choice = 2
        editor.handle_popup("select")
        self.assertEqual(editor.popup, "Header")
        self.assertIn("✓ Wi-Fi signal", editor.popup_entries()[2])

    def test_wallpaper_favourites_survive_and_empty_folder_is_safe(self):
        name = "wall-Dharmx_abstract-Test.png"
        (self.home / "wallpapers" / name).touch()
        editor = self.editor()
        editor.popup = "Wallpaper"
        editor.collection = editor.collections().index("Abstract")
        editor.handle_popup("start")
        self.assertEqual(editor.grouped_wallpapers()["Favourites"], [name])
        again = self.editor()
        again.popup = "Wallpaper"
        again.collection = again.collections().index("Favourites")
        again.handle_popup("start")
        self.assertEqual(again.wall_choices(), [])
        again.handle_popup("select")
        again.handle_popup("back")
        self.assertTrue(again.folder_picker)

    def test_imported_folder_names_merge_with_existing_categories(self):
        files = ("wall-Cars-F40.png", "wall-Dharmx_cars-Skyline-1234abcd.png")
        for name in files:
            (self.home / "wallpapers" / name).touch()
        editor = self.editor()
        self.assertEqual(set(editor.grouped_wallpapers()["Cars"]), set(files))
        self.assertFalse(any("Dharmx" in name for name in editor.collections()))
        self.assertEqual(editor.wall_name(files[1]), "Skyline")

    def test_wallpaper_filter_preview_cancel_and_apply(self):
        for name in ("wall-JDM-Tokyo.png", "wall-Live-PSP-Glacier.png"):
            (self.home / "wallpapers" / name).touch()
        editor = self.editor()
        editor.popup = "Wallpaper"
        editor.collection = editor.collections().index("Live")
        self.assertEqual(editor.wall_choices(), ["wall-Live-PSP-Glacier.png"])
        editor.handle_popup("erase")
        self.assertEqual(editor.preview_mode, 1)
        editor.handle_popup("erase")
        self.assertEqual(editor.preview_mode, 2)
        editor.handle_popup("erase")
        self.assertEqual(editor.preview_mode, 0)
        editor.handle_popup("erase")
        editor.handle_popup("back")
        self.assertEqual(editor.wall, "-")
        editor.handle_popup("next_tab")
        editor.handle_popup("select")
        self.assertEqual(editor.wall, "wall-JDM-Tokyo.png")


if __name__ == "__main__":
    unittest.main()
