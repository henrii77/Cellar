import base64
import io
import unittest
from unittest.mock import patch

from PIL import Image
from backend.worker import Session, equation_png


class Equations(unittest.TestCase):
    def test_transparent_theme_color(self):
        result = equation_png(r"\frac{1}{2} + \sqrt{x}", 20, "#abcdef")
        image = Image.open(io.BytesIO(base64.b64decode(result["image"])))
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(image.getchannel("A").getextrema(), (0, 255))
        self.assertEqual(image.getpixel((0, 0))[:3], (171, 205, 239))

    def test_no_kernel(self):
        session = Session()
        with patch("backend.worker.emit") as emit:
            session.handle(dict(op="render", key="a", equation="x^2", size=18, color="#dddddd"))
        self.assertIn("image", emit.call_args.kwargs)
        self.assertIsNone(session.manager)
        self.assertTrue(session.tasks.empty())

    def test_size_limit(self):
        self.assertFalse(equation_png("x" * 2049, 18, "#cccccc"))
