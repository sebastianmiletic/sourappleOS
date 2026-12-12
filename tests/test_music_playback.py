"""Cover pause accounting and queue behavior when the Music app has closed."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
from music_store import next_queued_track, playback_position


class BackgroundMusicTests(unittest.TestCase):
    def test_clock_stays_at_pause_position(self):
        state = {"started": 100, "duration": 60, "paused": True, "paused_at": 117}
        self.assertEqual(playback_position(state, now=140), (17, 60))

    def test_finished_track_advances_to_existing_successor(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a, missing, b = (root / f"{label}.mp3" for label in ("first", "missing", "last"))
            a.touch()
            b.touch()
            state = {"filename": str(a), "queue": list(map(str, (a, missing, b))),
                     "started": 100, "duration": 30}
            self.assertIsNone(next_queued_track(state, now=110))
            self.assertEqual(next_queued_track(state, now=131), b)
            self.assertIsNone(next_queued_track(dict(state, filename=str(b)), now=131))
            self.assertIsNone(next_queued_track(dict(state, preview=True), now=131))

    def test_native_pause_and_resume_keep_the_same_decoder(self):
        from unittest.mock import patch
        from music_store import set_paused

        state = {"pid": 1010, "socket": "/run/testing", "started": 100, "duration": 60}
        with patch("music_store.mpv_command") as command, patch("music_store.time.monotonic", return_value=117):
            self.assertIs(set_paused(state, True), state)
            command.assert_called_once_with(state, "set_property", "pause", True)
            self.assertEqual(playback_position(state, now=140), (17, 60))
            set_paused(state, True)
            self.assertEqual(command.call_count, 1)
        with patch("music_store.mpv_command") as command, patch("music_store.time.monotonic", return_value=140):
            self.assertIs(set_paused(state, False), state)
            command.assert_called_once_with(state, "set_property", "pause", False)
            self.assertEqual(playback_position(state, now=143), (20, 60))
            self.assertEqual(state["pid"], 1010)
