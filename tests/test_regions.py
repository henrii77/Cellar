import unittest
from copy import deepcopy

from core.notebook import Model, blank, python_source


class RegionProjection(unittest.TestCase):
    def setUp(self):
        cells = [
            dict(blank("markdown"), source=["# Notes\n", "\n", "🌎"]),
            dict(blank(), source="if True:\n\tprint('π')\n"),
            dict(blank("raw"), source="plain"),
            blank(),
        ]
        self.book = dict(nbformat=4, nbformat_minor=4, cells=cells)
        self.model = Model(deepcopy(self.book))
        self.body = self.model.compose(self.model.keys())
        self.spans = [(h, e + 1, k) for k, h, _, e in self.model.parts]

    def test_selection_stays_in_anchor_cell(self):
        clamp = self.model.clamp_selection
        for _, head, start, end in self.model.parts:
            anchor = (start + end) // 2
            self.assertEqual(clamp(anchor, 0), (anchor, start))
            self.assertEqual(clamp(anchor, len(self.body)), (anchor, end))
            self.assertEqual(clamp(head, end + 1), (start, end))
            self.assertEqual(clamp(end, start), (end, start))
            self.assertEqual(clamp(start, anchor), (start, anchor))

    def test_round_trip(self):
        self.assertNotIn("# %%", self.body)
        self.model.read(self.body, reversed(self.spans))
        self.assertEqual(self.book, self.model.export())

    def test_literal_headers_are_ordinary_source(self):
        header = "# %% [code] c1\n"
        start = self.model.parts[-1][2]
        h, e, k = self.spans[-1]
        self.spans[-1] = h, e + len(header), k
        self.model.read(self.body[:start] + header + self.body[start:], self.spans)
        self.assertEqual(self.model.cells[k]["source"], header)
        self.assertEqual(len(self.model.keys()), 4)

    def test_lsp(self):
        spans = [
            (h, e)
            for h, e, k in self.spans
            if self.model.cells[k]["cell_type"] == "code"
        ]
        masked = python_source(self.body, spans)
        self.assertEqual(self.body.count("\n"), masked.count("\n"))
        self.assertEqual(
            masked.splitlines().index("if True:"),
            self.body.splitlines().index("if True:"),
        )
        self.assertEqual(masked.strip(), self.book["cells"][1]["source"].strip())

    def test_damaged_region_rejected_atomically(self):
        for spans in (self.spans[:-1], self.spans[1:], self.spans * 2, []):
            with self.assertRaises(ValueError):
                self.model.read(self.body.replace("Notes", "Other"), spans)
            self.assertEqual(self.book, self.model.export())

    def test_empty_notebook(self):
        model = Model(dict(nbformat=4, cells=[]))
        body = model.compose(model.keys())
        model.read(body, [(0, len(body), "c1")])
        self.assertEqual(model.export()["cells"], [blank()])
