import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from rendering.frames import Motion, can_defer_insert, visible_range


class Resize(unittest.TestCase):
    def test_settle_once_after_latest_size(self):
        motion = Motion()
        self.assertEqual(motion.sample((900, 600), 1), (False, False))
        self.assertEqual(motion.sample((890, 600), 2), (True, False))
        self.assertEqual(motion.sample((890, 550), 2.1), (True, False))
        self.assertEqual(motion.sample((890, 550), 2.17), (False, False))
        self.assertEqual(motion.sample((890, 550), 2.25), (False, True))
        self.assertFalse(motion.until)
        self.assertEqual(motion.sample((890, 550), 3), (False, False))

    def test_visible_window_includes_neighbors(self):
        parts = [(str(i), i * 100, i * 100 + 2, i * 100 + 98) for i in range(1000)]
        self.assertEqual(visible_range(parts, 50007, 50210), range(498, 505))
        self.assertEqual(visible_range(parts, 0, 0), range(3))
        self.assertEqual(visible_range(parts, 99900, 99999), range(997, 1000))

    def test_tall_cell_and_boundary(self):
        parts = [("a", 0, 2, 9000), ("b", 9002, 9004, 9010)]
        self.assertEqual(visible_range(parts, 100, 9001, 0), range(1))
        self.assertEqual(visible_range(parts, 9002, 9011, 0), range(1, 2))


class Typing(unittest.TestCase):
    def test_only_defer_inserts_that_stay_on_one_row_inside_padding(self):
        view = Mock()
        layout = SimpleNamespace(right=920, padding=16)
        doc = SimpleNamespace(view=view, renderer=SimpleNamespace(layout=layout))
        point = SimpleNamespace(pt=10)
        change = SimpleNamespace(a=point, b=point, str="x")
        for x, y, expected in [(904, 22, True), (905, 22, False), (45, 44, False)]:
            view.text_to_layout.side_effect = [(x, y), (45, 22)]
            self.assertEqual(can_defer_insert(doc, change), expected)

        change.str = "a\nb"
        self.assertFalse(can_defer_insert(doc, change))
        change.str = ""
        change.b = SimpleNamespace(pt=11)
        self.assertFalse(can_defer_insert(doc, change))
