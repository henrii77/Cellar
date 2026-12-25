import unittest
from html import unescape

from rendering.text_layout import wrap_text, wrap_token


class TextLayoutTests(unittest.TestCase):
    def test_output(self):
        self.assertEqual(wrap_text("  x\r\n\n<y>&", 8), "&nbsp;&nbsp;x<br><br>&lt;y&gt;&amp;")

    def test_resize(self):
        url = "https://example.com/" + "x" * 90
        for columns in (12, 60, 120):
            lines = wrap_text(url, columns).split("<br>")
            self.assertEqual("".join(lines), url)
            self.assertTrue(all(len(line) <= columns for line in lines))

    def test_literal_markup(self):
        self.assertEqual(
            wrap_text("<strong>**bold**</strong>", 40), "&lt;strong&gt;**bold**&lt;/strong&gt;"
        )

    def test_unicode(self):
        self.assertEqual(wrap_text("漢字e\u0301xy", 5), "漢字e\u0301<br>xy")

    def test_preformatted(self):
        self.assertEqual(
            wrap_text("  abc\n  def", 5),
            "&nbsp;&nbsp;abc<br>&nbsp;&nbsp;def",
        )

    def test_proportional_url(self):
        url = "https://example.org/" + "W" * 350 + "/end?a=1&b=2"
        for width in (1, 15, 75, 165):
            lines = wrap_token(url, width, link=True).split("<br>")
            self.assertEqual(unescape("".join(lines)), url)
            self.assertTrue(all(line.count("W") <= max(1, width // 2) for line in lines))
        self.assertIn("/<br>", wrap_token(url, 40, link=True))
        self.assertIn("&amp;", wrap_token(url, 40, link=True))

    def test_proportional_text_escaping(self):
        self.assertEqual(wrap_token("WiiW", 3), "Wi<br>iW")
        self.assertEqual(wrap_token("<b>", 20), "&lt;b&gt;")
