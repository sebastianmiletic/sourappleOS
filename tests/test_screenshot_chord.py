"""The screenshot gesture accepts both input orders and fires once per chord."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
from photos import ScreenshotChord


class ScreenshotChordTests(unittest.TestCase):
    def test_both_orders_and_no_repeat(self):
        up = (3, 17, -1)
        x = (1, 307, 1)
        for first, second in ((up, x), (x, up)):
            chord = ScreenshotChord()
            with patch("photos.time.monotonic", side_effect=[10, 10.1, 10.2]):
                self.assertFalse(chord.feed(*first))
                self.assertTrue(chord.feed(*second))
                self.assertFalse(chord.feed(*second))
            self.assertFalse(chord.feed(3, 17, 0))
            self.assertFalse(chord.feed(1, 307, 0))
            self.assertTrue(chord.armed)

    def test_volume_buttons_and_unrelated_presses_do_not_trigger(self):
        chord = ScreenshotChord()
        self.assertFalse(chord.feed(1, 114, 1))
        self.assertFalse(chord.feed(1, 115, 1))
        with patch("photos.time.monotonic", side_effect=[10, 10.5]):
            self.assertFalse(chord.feed(1, 544, 1))
            self.assertFalse(chord.feed(1, 307, 1))
