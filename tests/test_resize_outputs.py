import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

# Load through the package namespace, as Sublime does.
root = Path(__file__).resolve().parents[1]
with unittest.mock.patch.object(sys, "path", [str(root.parent), *sys.path]):
    Outputs = importlib.import_module(root.name + ".rendering.outputs").Outputs


class ImageResize(unittest.TestCase):
    def test_multiple_images_scale_from_original_and_preserve_other_output(self):
        outputs = Outputs(None, None)
        outputs.preview = Mock(
            side_effect=[
                {"image": "abc", "width": 800, "height": 400},
                {"text": "intervening text"},
                {"image": "def", "width": 300, "height": 600},
            ]
        )
        body = outputs.render("a", [{}, {}, {}], {"width": 400}, SimpleNamespace(columns=40))
        narrow = outputs.resized("a", 125, body)
        self.assertIn('width="125" height="62"', narrow)
        self.assertIn('width="125" height="250"', narrow)
        self.assertIn("intervening&nbsp;text", narrow)
        self.assertIn("base64,abc", narrow)
        wide = outputs.resized("a", 1200, body)
        self.assertIn('width="800" height="400"', wide)
        self.assertIn('width="300" height="600"', wide)
        self.assertIs(outputs.resized("a", 400, body), body)
        self.assertEqual(outputs.preview.call_count, 3)
        outputs.forget("a")
        self.assertFalse(outputs.images)
