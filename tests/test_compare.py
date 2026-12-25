"""Verify that the comparison build leaves the default package alone."""

import json
import tempfile
import unittest
from pathlib import Path

from tools.compare import build


class Comparison(unittest.TestCase):
    def test_isolated_commands_and_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            packages = Path(temp) / "Packages"
            original = packages / "SublBook"
            original.mkdir(parents=True)
            (original / "SublBook.sublime-syntax").touch()
            sentinel = original / "sublbook.py"
            sentinel.write_text("original")
            build(packages)
            dest = packages / "ZSublBookV2"
            commands = json.loads((dest / "Default.sublime-commands").read_text())
            self.assertIn("subl_book_next_rebuild", {c["command"] for c in commands})
            for command in commands:
                prefix = "Preferences: SublBook V2 " if command["command"] == "edit_settings" else "SublBook V2:"
                self.assertTrue(command["caption"].startswith(prefix))
            self.assertTrue((dest / "SublBookV2.sublime-settings").exists())
            self.assertFalse((dest / "notebook_lsp.py").exists())
            with self.assertRaises(SystemExit):
                build(packages)
            self.assertEqual(sentinel.read_text(), "original")
