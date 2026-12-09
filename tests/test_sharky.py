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
        self.operations = []

    def box(self, *args, **kwargs):
        self.operations.append(("box", args, kwargs))

    def text(self, *args, **kwargs):
        self.operations.append(("text", args, kwargs))

    def text_width(self, value, face):
        return len(value) * 10

    def draw_line(self, *args, **kwargs):
        self.operations.append(("line", args, kwargs))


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
            self.screen.operations.clear()
            self.menu.draw()
            self.assertTrue(self.screen.operations, sharky.ENTRIES[index][0])
            self.assertIn(("text",), {(operation[0],) for operation in self.screen.operations})
            self.assertIn(("box",), {(operation[0],) for operation in self.screen.operations})
            labels = [operation[1][0] for operation in self.screen.operations if operation[0] == "text"]
            self.assertIn(sharky.ENTRIES[index][0], labels)

    def test_selection_only_changes_highlight_and_never_calls_device_actions(self):
        self.menu.handle("right")
        selected = self.menu.index
        self.menu.handle("select")
        self.menu.handle("a")
        self.assertEqual(self.menu.index, selected)
        self.assertEqual(set(vars(self.menu)), {"screen", "index"})


if __name__ == "__main__":
    unittest.main()
