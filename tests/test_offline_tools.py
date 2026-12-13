from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
from offline_tools import calculate, read_page
from youtube_ui import results


class LocalToolsTests(unittest.TestCase):
    def test_calculator_allows_arithmetic_only(self):
        self.assertEqual(calculate("-(2 + 3) * 4 / 2"), -10)
        for expression in ("open('test')", "9 ** 99", "True", "1e999"):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                calculate(expression)

    def test_offline_page_drops_executable_content(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "reference.html"
            page.write_text("<h1>Reference</h1><script>bad()</script><style>body{}</style><p>Useful text.</p>")
            self.assertEqual(read_page(page), ("Reference", "Useful text."))

    def test_youtube_results_only_include_valid_video_ids(self):
        entries = [
            {"id": "aqz-KE-bpKQ", "title": "Big Buck Bunny", "channel": "Blender"},
            {"id": "bad/url?id=1", "title": "Invalid"},
            None,
        ]
        self.assertEqual(results(json.dumps({"entries": entries})),
                         (("aqz-KE-bpKQ", "Big Buck Bunny", "Blender"),))
