"""Geometry and invalidation regressions without a running Sublime instance."""

import unittest
from dataclasses import replace

from rendering.layout import CANVAS_OVERLAP, INLINE, Layout, wrap_position
from rendering.plan import CellPlan, PlanIndex


class Geometry(unittest.TestCase):
    def test_frame_and_output_alignment(self):
        for width in (375, 960, 1905):
            for em in (7, 10.8, 16.8, 19.2):
                for fold in (0, 22, 30):
                    g = Layout.measure(width, 25, em, fold, {})
                    self.assertEqual(g.fold, fold)
                    self.assertEqual(g.top, 24)
                    self.assertEqual(g.text_left - g.fold, 41)
                    self.assertEqual(g.right - g.fold, width - 25)
                    self.assertEqual(g.text_left + g.inner + g.padding, g.right)
                    self.assertLessEqual(g.output_width, g.inner)
                    center, style, size = g.ruler[0]
                    self.assertEqual((style, size), ("solid", 24))
                    self.assertAlmostEqual(center * em + size / 2, g.total + INLINE)
                    self.assertLessEqual(g.right + 1 + g.tail + INLINE + em, g.total)

    def test_preview_fits_beside_fold_marker_and_caret(self):
        for width in (375, 960, 1905):
            for em in (6, 7, 9, 10.8, 12, 16.8, 19.2):
                g = Layout.measure(width, 25, em, 22, {})
                painted = g.preview_width - CANVAS_OVERLAP
                self.assertLess(g.fold + painted + 2 * INLINE + em, g.total)
                self.assertLessEqual(
                    g.preview_content_width + 2 * (g.margin + g.padding + 1), g.preview_width
                )
                self.assertGreaterEqual(g.preview_width, g.inner)

    def test_preview_reaches_right_margin_at_sample_zoom(self):
        for width in (375, 960, 1905):
            g = Layout.measure(width, 21, 9, 22, {})
            self.assertGreaterEqual(g.preview_width - CANVAS_OVERLAP, width - g.margin)

    def test_top_padding_does_not_move_horizontal_edges(self):
        custom = Layout.measure(720, 20, 9, 0, {"notebook_top_padding": 0})
        self.assertEqual(custom.top, 0)
        self.assertEqual(replace(custom, top=24), Layout.measure(720, 20, 9, 0, {}))

    def test_unusual_settings(self):
        g = Layout.measure(
            72,
            0,
            0,
            22,
            {
                "cell_margin": 2000,
                "cell_padding": -42,
                "active_cell_indicator": "none",
                "cell_border": False,
            },
        )
        self.assertGreater(g.inner, 0)
        self.assertGreaterEqual(g.columns, 1)
        self.assertEqual(g.stripe_width, 0)
        self.assertFalse(g.border)
        self.assertEqual(Layout.measure(720, 25, 10, False, {"cell_margin": 0}).ruler, [])

    def test_wrap_prefers_words_but_progresses_on_links(self):
        self.assertEqual(wrap_position("some words", 25), 20)
        self.assertEqual(wrap_position("x" * 32, 50), 50)
        self.assertEqual(wrap_position("", 15), 15)


class Invalidation(unittest.TestCase):
    def setUp(self):
        self.index = PlanIndex()
        self.plans = [
            CellPlan(
                key,
                "same",
                "code",
                key == "a",
                False,
                False,
                None,
                (False, False, False),
                (),
                key == "c",
                0,
            )
            for key in "abc"
        ]
        current, changed, removed = self.index.diff(self.plans, "theme")
        self.assertEqual(changed, set("abc"))
        self.index.commit(current, "theme")

    def test_noop_and_selection(self):
        self.assertFalse(self.index.diff(self.plans, "theme")[1])
        move = [replace(p, active=p.key == "b") for p in self.plans]
        self.assertEqual(self.index.diff(move, "theme")[1], set("ab"))

    def test_one_edit_and_async_output(self):
        self.plans[1] = replace(self.plans[1], source="edited")
        self.assertEqual(self.index.diff(self.plans, "theme")[1], {"b"})
        self.index.dirty.add("c")
        self.assertEqual(self.index.diff(self.plans, "theme")[1], {"b", "c"})

    def test_structure_and_layout(self):
        self.assertEqual(self.index.diff(self.plans, "resize")[1], set("abc"))
        self.assertEqual(self.index.diff(self.plans[::-1], "theme")[1], set("abc"))
        _, changed, removed = self.index.diff(self.plans[1:], "theme")
        self.assertEqual((changed, removed), (set("bc"), {"a"}))
