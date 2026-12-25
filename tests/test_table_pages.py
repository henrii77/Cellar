import unittest

from rendering.table_layout import (
    column_page,
    markdown_table,
    page_controls,
    table_preview,
    wrap_cell,
)


class TablePages(unittest.TestCase):
    def test_round_trip(self):
        headers = ["field%03d" % i for i in range(80)]
        raw = ("<table><tr><th></th>" + "".join("<th>%s</th>" % h for h in headers)
               + "</tr><tr><th>row</th>" + "<td>42</td>" * len(headers) + "</tr></table>")
        for width in (220, 1200, 8000):
            anchor, previous = 0, None
            seen = []
            while anchor is not None:
                body, page = table_preview(raw, width, 10, "#222222", "#cccccc", anchor)
                self.assertIn("row", body)
                self.assertEqual(page["prev"], previous)
                self.assertEqual(page["first"], anchor + 1)
                seen.extend(h for h in headers if h in body)
                controls = page_controls(page, 3)
                self.assertEqual(controls.count("columns-3-"),
                                 int(previous is not None) + int(page["next"] is not None))
                previous, anchor = anchor, page["next"]
            self.assertEqual(seen, headers)

    def test_resize_and_small_table(self):
        for width in (1, 20, 60, 1000):
            indices, page = column_page([8] * 20, width, 2, 13, False)
            self.assertIn(13, indices)
            if width == 1000:
                self.assertEqual(page_controls(page, 0), "")

    def test_image_pages(self):
        from backend.worker import table_png
        rows = [[""] + ["漢字%d" % i for i in range(42)], ["index"] + ["1"] * 42]
        anchor = 0
        while anchor is not None:
            result = table_png(rows, dict(width=375, anchor=anchor))
            self.assertLessEqual(result["width"], 750)
            page = result["page"]
            self.assertEqual(page["first"], anchor + 1)
            self.assertEqual(page["total"], 42)
            anchor = page["next"]
        self.assertEqual(page["last"], 42)

    def test_dividers(self):
        raw = ("<table><tr><th>A</th><th>B</th></tr>"
               "<tr><td>&lt;x&gt; &amp; long words</td><td>1</td></tr></table>")
        body, _ = table_preview(raw, 140, 10, "#222222", "#cccccc")
        self.assertIn("&lt;x&gt;", body)
        self.assertIn("<br>", body)
        self.assertEqual(body.count("border-left:1px"), 3)
        # The header, first wrapped line and continuation cover the entire row.
        self.assertIn("padding:0.27rem 0 0.27rem 0", body)
        self.assertIn("padding:0.35rem 0 0 0", body)
        self.assertIn("padding:1px 0 0.27rem 0", body)
        single = "<table><tr><th>A</th></tr></table>"
        body, _ = table_preview(single, 140, 10, "#222222", "#cccccc")
        self.assertNotIn("border-left", body)

    def test_image_dividers(self):
        import base64
        import io

        from PIL import Image

        from backend.worker import table_png

        result = table_png([["A", "B", "C"], ["1", "2", "3"]],
                           dict(background="#000000", foreground="#ffffff"))
        image = Image.open(io.BytesIO(base64.b64decode(result["image"])))
        rules = [x for x in range(image.width)
                 if all(image.getpixel((x, y)) == (61, 61, 61) for y in range(image.height))]
        self.assertEqual(len(rules), 4)
        self.assertGreater(min(rules), 0)
        self.assertLess(max(rules), image.width - 1)

    def test_markdown_pages(self):
        rows = [["Column%d" % i for i in range(12)]] + [
            ["R%dC%d" % (r, c) for c in range(12)] for r in range(57)
        ]
        args = (rows, [None]*12, 222, 10.8, "#303030", "#dedede", 3)
        first = markdown_table(*args)
        self.assertIn("Rows 1–25 of 57", first)
        self.assertIn('href="mdrow-3-25"', first)
        self.assertIn('href="mdcol-3-2"', first)
        self.assertIn("R24C0", first)
        last = markdown_table(*args, 11, 50, links={(57,11): "https://example.org/?a=1&b=2"})
        self.assertIn('href="mdrow-3-25"', last)
        self.assertIn("R56C11", last)
        self.assertIn('href="https://example.org/?a=1&amp;b=2"', last)
        self.assertNotIn("R24C0", last)

    def test_markdown_cells(self):
        rows = [["Header"], ["<b>"], ["1234567890"*10 + "END"]]
        body = markdown_table(rows, ["center"], 152, 10, "#000000", "#ffffff", 0)
        self.assertIn("&lt;b&gt;", body)
        self.assertIn("END", body)
        self.assertNotIn("…", body)
        self.assertEqual(wrap_cell("中文中文", 4), ["中文", "中文"])
