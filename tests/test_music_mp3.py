"""Verify the provider response checks without sending conversion requests."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
import music_store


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
