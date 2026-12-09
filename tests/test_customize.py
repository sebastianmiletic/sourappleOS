import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from PIL import Image


# The controller editor imports the on-device SDL binding; tests only exercise its state model.
fake_display = types.ModuleType("display")
fake_display.battery = lambda: 62
sys.modules.setdefault("display", fake_display)

MODULE_PATH = Path(__file__).resolve().parents[1] / "source/explorer/customize.py"
spec = importlib.util.spec_from_file_location("sourapple_customize", MODULE_PATH)
customize = importlib.util.module_from_spec(spec)
spec.loader.exec_module(customize)


class HomeCustomizeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / "home-slide"
        (self.home / "wallpapers").mkdir(parents=True)
        customize.HOME = self.home

    def tearDown(self):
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
        self.assertIn("version 3\n", saved)
        self.assertIn("font 3\nfont_size 20\n", saved)
        self.assertIn("header-left 7 2\n", saved)
        self.assertIn("header-center 1\n", saved)
        self.assertIn("header-right 8\n", saved)

    def test_wifi_picker_is_multi_select(self):
        editor = self.editor()
        editor.header_slot = 0
        editor.popup = "Header"
        editor.choice = 2
        editor.handle_popup("select")
        self.assertEqual(editor.popup, "Header")
        self.assertIn("✓ Wi-Fi signal", editor.popup_entries()[2])

    def test_custom_home_tile_art_has_all_layout_variants(self):
        assets = Path(__file__).resolve().parents[1] / "assets/home-tiles"
        expected_sizes = {"": (268, 352), "-compact": (230, 302),
                          "-bright": (166, 217), "-side": (166, 217)}
        for name in ("balatro", "fishy", "opencloud"):
            for suffix, size in expected_sizes.items():
                with self.subTest(name=name, suffix=suffix):
                    with Image.open(assets / f"{name}{suffix}.png") as image:
                        self.assertEqual(image.size, size)


if __name__ == "__main__":
    unittest.main()
