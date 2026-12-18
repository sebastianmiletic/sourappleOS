import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "source" / "sourapple-update.py"
spec = importlib.util.spec_from_file_location("updater", SOURCE)
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)
FRONTEND = "opt/muos/script/mux/frontend.sh"


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.archive = self.base / "update.tar.gz"

    def archive_with(self, name=FRONTEND, type_=tarfile.REGTYPE):
        with tarfile.open(self.archive, "w:gz") as archive:
            member = tarfile.TarInfo(name)
            member.type = type_
            content = b"#!/bin/sh\n"
            member.size = len(content) if member.isfile() else 0
            archive.addfile(member, io.BytesIO(content) if member.isfile() else None)

    def test_version_is_device_specific_and_numeric(self):
        self.assertGreater(updater.version("rg35xx-pro-db2a3bd0-v2.10.0"),
                           updater.version("rg35xx-pro-db2a3bd0-v2.9.0"))
        with self.assertRaises(ValueError):
            updater.version("rg35xx-h-db2a3bd0-v2.9.0")

    def test_rejects_paths_links_and_user_configuration(self):
        for name, kind in (("../" + FRONTEND, tarfile.REGTYPE),
                           (FRONTEND, tarfile.SYMTYPE),
                           ("opt/muos/config/sourapple/lock.json", tarfile.REGTYPE)):
            with self.subTest(name=name, kind=kind):
                self.archive_with(name, kind)
                with self.assertRaises(ValueError):
                    updater.payload_files(self.archive, self.base / "stage")

    def test_apply_rolls_back_on_symlink_destination(self):
        root = self.base / "root"
        backup = self.base / "backup"
        stage = self.base / "stage"
        other = "opt/sourapple/update.py"
        for base, content in ((root, "old"), (stage, "new")):
            path = base / FRONTEND
            path.parent.mkdir(parents=True)
            path.write_text(content)
            (base / other).parent.mkdir(parents=True)
        (root / other).symlink_to(self.base / "outside")
        (stage / other).write_text("new")
        with self.assertRaises(ValueError):
            updater.install(stage, {FRONTEND, other}, root, backup)
        self.assertEqual((root / FRONTEND).read_text(), "old")

    def test_allowed_payload_and_checksum(self):
        self.archive_with()
        stage = self.base / "stage"
        self.assertEqual(updater.payload_files(self.archive, stage), {FRONTEND})
        digest = updater.hashlib.sha256(self.archive.read_bytes()).hexdigest()
        updater.verify(self.archive, updater.digest_from(f"{digest}  asset.tar.gz"))
        with self.assertRaises(ValueError):
            updater.verify(self.archive, "0" * 64)

    def test_check_does_not_download_without_approval(self):
        from unittest.mock import patch
        tag = 'rg35xx-pro-db2a3bd0-v1.3.0'
        with patch.object(updater, 'STATE', self.base / 'state'), \
             patch.object(updater, 'STATUS', self.base / 'status'), \
             patch.object(updater, 'NOTICE', self.base / 'notice'), \
             patch.object(updater, 'wifi_connected', return_value=True), \
             patch.object(updater, 'latest_release', return_value=(tag, 100, "Better system updates.")), \
             patch.object(updater, 'fetch') as fetch:
            self.assertTrue(updater.check())
            fetch.assert_not_called()
            self.assertEqual((self.base / 'notice').read_text().splitlines()[0], tag)
            self.assertFalse((updater.STATE / 'queued').exists())
            with self.assertRaises(ValueError):
                updater.queue('rg35xx-pro-db2a3bd0-v1.4.0')
            fetch.assert_not_called()

    def test_queue_verifies_accepted_release_before_install(self):
        from unittest.mock import patch
        import shutil
        self.archive_with()
        tag = 'rg35xx-pro-db2a3bd0-v1.3.0'
        digest = updater.hashlib.sha256(self.archive.read_bytes()).hexdigest()
        def download(url, target, _limit, *, progress=None):
            if url.endswith('.sha256'):
                target.write_text(digest)
            else:
                shutil.copy2(self.archive, target)
                if progress:
                    progress(target.stat().st_size)
        with patch.object(updater, 'STATE', self.base / 'state'), \
             patch.object(updater, 'STATUS', self.base / 'status'), \
             patch.object(updater, 'NOTICE', self.base / 'notice'), \
             patch.object(updater, 'wifi_connected', return_value=True), \
             patch.object(updater, 'latest_release', return_value=(tag, self.archive.stat().st_size, "Better system updates.")), \
             patch.object(updater, 'fetch', side_effect=download):
            updater.queue(tag)
            self.assertEqual((updater.STATE / 'queued' / 'tag').read_text(), tag)
            self.assertTrue((updater.STATE / 'queued' / updater.ARCHIVE).is_file())
            self.assertEqual(updater.json.loads((self.base / 'status').read_text())['state'], 'queued')
            progress = (self.base / 'sourapple-update-progress').read_text().splitlines()
            self.assertEqual(progress[0], tag)
            self.assertEqual(progress[1], f'ready {self.archive.stat().st_size} {self.archive.stat().st_size}')

    def test_offline_does_not_contact_github(self):
        from unittest.mock import patch
        with patch.object(updater, 'STATE', self.base / 'state'), \
             patch.object(updater, 'STATUS', self.base / 'status'), \
             patch.object(updater, 'NOTICE', self.base / 'notice'), \
             patch.object(updater, 'wifi_connected', return_value=False), \
             patch.object(updater, 'latest_release') as latest:
            self.assertFalse(updater.check())
            latest.assert_not_called()

    def test_identity_retains_base_and_uses_installed_release(self):
        from unittest.mock import patch
        root = self.base / 'root'
        generator = root / 'opt/muos/script/system/os_release.sh'
        generator.parent.mkdir(parents=True)
        generator.write_text('original generator\n')
        base = root / 'opt/muos/config/system/version'
        base.parent.mkdir(parents=True)
        base.write_text('2606.0_ANDROMEDA')
        release = root / 'usr/lib/os-release'
        release.parent.mkdir(parents=True)
        release.write_text('ID=muos\nBUILD_ID=db2a3bd0\n')
        state = self.base / 'state'
        state.mkdir()
        (state / 'installed').write_text('rg35xx-pro-db2a3bd0-v1.2.0')
        with patch.object(updater, 'STATE', state):
            updater.ensure_identity(root)
            updater.ensure_identity(root)
        self.assertIn('ID=sourappleos\n', release.read_text())
        self.assertIn('VERSION_ID=1.2.0\n', release.read_text())
        self.assertIn('BASE_BUILD_ID=db2a3bd0\n', release.read_text())
        self.assertIn('BASE_VERSION_ID=2606.0\n', release.read_text())
        self.assertEqual((state / 'base-identity/os_release.sh').read_text(), 'original generator\n')
        self.assertEqual((root / 'etc/sourapple-release').read_text(), release.read_text())
        self.assertEqual(base.read_text(), '2606.0_ANDROMEDA')

    def test_release_note_is_short_plain_text(self):
        self.assertEqual(updater.release_summary('# Changes\nImproves **updates**. More details.'), 'Improves updates.')
        self.assertEqual(updater.release_summary(None), updater.DEFAULT_SUMMARY)
        self.assertLessEqual(len(updater.release_summary('Long description ' * 22)), 120)

    def test_interrupted_install_restores_existing_files_and_removes_new_files(self):
        from unittest.mock import patch
        root = self.base.resolve() / 'root'
        stage = self.base.resolve() / 'stage'
        backup = self.base.resolve() / '.update-backup-test'
        journal = self.base / 'journal'
        other = 'opt/sourapple/update.py'
        for path, content in ((root / FRONTEND, 'previous'), (stage / FRONTEND, 'new'), (stage / other, 'new file')):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        with patch.object(updater.os, 'sync'), patch.object(updater, 'read_version', return_value=(1, 2, 1)):
            updater.install(stage, {FRONTEND, other}, root, backup, journal, 'rg35xx-pro-db2a3bd0-v1.2.2')
            self.assertTrue(journal.is_file())
            self.assertEqual((root / FRONTEND).read_text(), 'new')
            self.assertTrue(updater.recover_install(journal, root, backup.parent))
        self.assertEqual((root / FRONTEND).read_text(), 'previous')
        self.assertFalse((root / other).exists())
        self.assertFalse(journal.exists())
