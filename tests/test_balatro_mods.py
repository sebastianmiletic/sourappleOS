"""Exercise the enable/restart/disable flow with isolated add-on directories."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "source/explorer/balatro/mods.py"
spec = importlib.util.spec_from_file_location("sourapple_mods", MODULE)
mods = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mods)


class BalatroModSelectionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        self.enterContext(patch.multiple(
            mods, SAVE=root, ACTIVE=root / "active", STAGED=root / "staged",
            UPDATES=root / "updates", PENDING=root / "pending.json",
            LOADER=root / "liblovely.so",
        ))
        for folder in (mods.ACTIVE, mods.STAGED, mods.UPDATES):
            folder.mkdir()
        mods.LOADER.touch()

    def test_each_imported_mod_can_be_enabled_and_disabled(self):
        names = ("Steamodded", "Talisman", "Amulet", "Cryptid", "HandyBalatro",
                 "BMM-Compat", "Deck Creator", "GlowypumpkinCommunityDeck")
        for name in names:
            folder = mods.STAGED / name
            folder.mkdir()
            (folder / "payload").write_text(name)
        marker = mods.SAVE / "wave-mods-restart"
        for name in names:
            with self.subTest(name=name):
                mods.toggle(name)
                mods.inventory()
                self.assertTrue(marker.exists())
                self.assertFalse((mods.ACTIVE / name).exists())
                mods.apply_selection()
                mods.inventory()
                self.assertEqual((mods.ACTIVE / name / "payload").read_text(), name)
                if name == "Cryptid":
                    self.assertTrue((mods.ACTIVE / "Amulet").is_dir())
                self.assertFalse(marker.exists())
                mods.toggle(name)
                mods.apply_selection()
                mods.inventory()
                self.assertEqual((mods.STAGED / name / "payload").read_text(), name)
                self.assertFalse((mods.ACTIVE / name).exists())
                self.assertFalse(marker.exists())

    def test_disabled_dependency_disables_its_dependents(self):
        for name in ("Steamodded", "Amulet", "Cryptid"):
            (mods.ACTIVE / name).mkdir()
        mods.toggle("Amulet")
        mods.apply_selection()
        self.assertEqual(mods.folders(mods.ACTIVE), {"Steamodded"})


    def test_legacy_multiplayer_can_be_disabled_but_not_reenabled(self):
        for name in ("Steamodded", "Multiplayer"):
            (mods.ACTIVE / name).mkdir()
        mods.toggle("Multiplayer")
        mods.apply_selection()
        self.assertEqual(mods.folders(mods.ACTIVE), {"Steamodded"})
        with self.assertRaisesRegex(ValueError, "retired"):
            mods.toggle("Multiplayer")
