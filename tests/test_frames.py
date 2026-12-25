import unittest

from rendering.frames import Motion, visible_range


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

    def test_height_only_does_not_start_width_reflow(self):
        motion = Motion()
        motion.sample((900, 600), 0)
        self.assertEqual(motion.sample((900, 380), 1), (True, False))
        self.assertFalse(motion.until)

    def test_frame_interval_recovers_after_slow_draws(self):
        motion = Motion()
        self.assertEqual(motion.interval(1), 16)
        self.assertEqual(motion.interval(300), 50)
        for _ in range(12):
            motion.interval(4)
        self.assertEqual(motion.interval(4), 16)
