import unittest

from text_layout import wrap_text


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
