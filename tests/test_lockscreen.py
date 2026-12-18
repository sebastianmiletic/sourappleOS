from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source/explorer'))
from lockscreen import lock_idle_expired, LOCK_IDLE_SECONDS


class LockTimeoutTests(unittest.TestCase):
    def test_shutdown_only_after_sixty_seconds_of_inactivity(self):
        self.assertEqual(LOCK_IDLE_SECONDS, 60)
        self.assertFalse(lock_idle_expired(69.99, 10, False))
        self.assertTrue(lock_idle_expired(70, 10, False))
        self.assertFalse(lock_idle_expired(70, 65, False))

    def test_never_shutdown_during_authenticated_unlock(self):
        self.assertFalse(lock_idle_expired(100, 10, True))

    def test_wallpaper_is_undimmed_by_default(self):
        import tempfile
        from unittest.mock import patch
        import lockscreen
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(lockscreen, 'APPEARANCE', Path(temp) / 'appearance.json'):
            self.assertEqual(lockscreen.appearance()['dim'], 'Off')

    def test_idle_detection_handles_saver_and_firmware_state(self):
        import tempfile
        from unittest.mock import patch
        import lockscreen
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(lockscreen, 'IDLE_MARKER', root / 'idle'), \
                    patch.object(lockscreen, 'SAVER_MARKER', root / 'saver'), \
                    patch.object(lockscreen, 'IDLE_STATE', root / 'state'):
                self.assertFalse(lockscreen.display_is_idle())
                (root / 'state').write_text('1')
                self.assertTrue(lockscreen.display_is_idle())
                (root / 'state').write_text('0')
                self.assertFalse(lockscreen.display_is_idle())
                (root / 'saver').touch()
                self.assertTrue(lockscreen.display_is_idle())
