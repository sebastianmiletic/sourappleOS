"""Cover pause accounting and queue behavior when the Music app has closed."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/explorer"))
from music_store import next_queued_track, playback_position
from connectivity import read_rows, volume_picker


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

    def test_mixer_channels_are_independent(self):
        state = {"pid": 1010, "socket": "/run/testing"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            effects, music = root / "effects", root / "music"
            effects.write_text("30\n")
            with (patch("connectivity.RUNTIME", root), patch("connectivity.EFFECTS_VOLUME", effects),
                  patch("music_store.MUSIC_VOLUME", music),
                  patch("music_store.current", return_value=state), patch("music_store.mpv_command") as player,
                  patch("connectivity.pipewire_nodes", return_value=[]),
                  patch("game_audio.game_streams", return_value={57: "101"}) as streams,
                  patch("connectivity.command", return_value="Volume: 0.50") as wire):
                volume_picker("left", "music")
                player.assert_called_once_with(state, "set_property", "volume", 95)
                self.assertEqual(music.read_text().strip(), "95")
                self.assertEqual(effects.read_text().strip(), "30")
                wire.assert_not_called()
                volume_picker("right", "effects")
                self.assertEqual(effects.read_text().strip(), "35")
                volume_picker("left", "game", 220)
                streams.assert_called_once_with([], 220)
                wire.assert_any_call("wpctl", "set-volume", "57", "45%")
                self.assertIn(["game", "Game audio", "45%"], read_rows("volume"))
