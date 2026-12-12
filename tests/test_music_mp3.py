"""Verify the provider response checks without sending conversion requests."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
import music_store
from music_ui import Music


class Mp3JuicesTests(unittest.TestCase):
    def test_search_keeps_only_valid_video_rows(self):
        response = {"items": [None, {"id": "../broken", "title": "Invalid"},
                              {"id": "qUe5IpDBcsM", "title": "The Flight of Apollo 11", "duration": "28:26"}]}
        with patch.object(music_store, "mp3_json", return_value=response) as request:
            results = music_store.mp3_search("Apollo 11")
        self.assertEqual([row["video_id"] for row in results], ["qUe5IpDBcsM"])
        self.assertEqual(request.call_args.args[1], music_store.MP3_SITE)

    def test_converter_rejects_non_provider_download_address(self):
        with patch.object(music_store, "mp3_json", return_value={"status": "ok", "link": "https://example.org/file"}):
            with self.assertRaisesRegex(ValueError, "unrecognized"):
                music_store.convert_mp3({"video_id": "qUe5IpDBcsM"})


    def test_completed_file_remains_downloaded_and_is_in_library(self):
        track = {"source": "mp3juices", "video_id": "qUe5IpDBcsM", "title": "Apollo"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            downloads = root / "Downloads"
            downloads.mkdir()
            key = music_store.download_key(track)
            with patch.multiple(music_store, ROOT=root, DOWNLOADS=downloads, SETTINGS=root / ".sourapple"):
                app = Music(None)
                app.set_tab(1)
                partial = downloads / f"Apollo [{key}].download"
                partial.write_bytes(b"partial")
                self.assertEqual(app.row_action(track), "Download")
                complete = partial.with_suffix(".mp3")
                partial.rename(complete)
                app.set_tab(1)
                self.assertEqual(app.row_action(track), "Downloaded")
                with patch.object(music_store, "convert_mp3") as converter:
                    self.assertEqual(music_store.download(track, lambda *_: None), complete)
                    converter.assert_not_called()
                app.set_tab(2)
                self.assertIn(complete, [row[2] for row in app.rows()])
