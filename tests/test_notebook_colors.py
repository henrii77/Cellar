import unittest

from rendering.notebook_colors import legacy_layers, luminance, palette


class NotebookColors(unittest.TestCase):
    def test_source_and_output_stay_distinct(self):
        for bg, fg in (
            ("#ffffff", "#222222"),
            ("#fcfdfd", "#333333"),
            ("#000000", "#eeeeee"),
            ("#2c2e34", "#c4c4c4"),
        ):
            with self.subTest(background=bg):
                source, canvas, stripe = palette(
                    dict(background=bg, foreground=fg, accent=bg)
                )
                if luminance(bg) > luminance(fg):
                    self.assertGreater(luminance(source), luminance(canvas))
                else:
                    self.assertLess(luminance(source), luminance(canvas))
                for surface in (source, canvas):
                    low, high = sorted((luminance(surface), luminance(stripe)))
                    self.assertGreaterEqual((high + 0.05) / (low + 0.05), 3)

    def test_readable_theme_accent_is_preserved(self):
        colors = dict(background="#202020", foreground="#cccccc", accent="#ffbb00")
        self.assertEqual(palette(colors)[2], colors["accent"])

    def test_legacy_scheme_starting_with_doctype(self):
        data = (
            b'<!DOCTYPE plist><plist version="1.0"><dict><key>settings</key>'
            b"<array><dict><key>scope</key><string>keyword</string></dict></array>"
            b"</dict></plist>"
        )
        self.assertEqual(legacy_layers(data), [{"scope": "keyword"}])
