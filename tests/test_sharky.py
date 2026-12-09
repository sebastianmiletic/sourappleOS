import importlib.util
import sys
import types
import unittest
from pathlib import Path


sys.modules.setdefault("display", types.ModuleType("display"))
MODULE_PATH = Path(__file__).resolve().parents[1] / "source/explorer/sharky.py"
spec = importlib.util.spec_from_file_location("sourapple_sharky", MODULE_PATH)
sharky = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sharky)


class FakeScreen:
    def __init__(self):
        self.epic_fonts = {}

    def box(self, *args, **kwargs):
        pass

    def text(self, *args, **kwargs):
        pass

    def text_width(self, value, face):
        return len(value) * 10

    def draw_line(self, *args, **kwargs):
        pass


class SharkyUiOnlyTests(unittest.TestCase):
    def setUp(self):
        self.screen = FakeScreen()
        self.menu = sharky.Sharky(self.screen)

    def test_dpad_only_changes_decorative_selection(self):
        self.assertEqual(self.menu.index, 0)
        self.menu.handle("right")
        self.assertEqual(self.menu.index, 1)
        self.menu.handle("left")
        self.assertEqual(self.menu.index, 0)
        self.menu.handle("select")
        self.assertEqual(self.menu.index, 0)

    def test_exit_does_not_launch_a_menu_feature(self):
        self.assertFalse(self.menu.handle("back"))
        self.assertFalse(self.menu.handle("home"))

    def test_every_menu_item_draws_as_a_static_mock(self):
        for index in range(len(sharky.ENTRIES)):
            self.menu.index = index
            self.menu.draw()


if __name__ == "__main__":
    unittest.main()
