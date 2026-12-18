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
