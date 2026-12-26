"""Exercise the boundary between inline wrap decorations and annotations."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from rendering.layout import Layout


class Borders(unittest.TestCase):
    def test_annotation_per_source_line_and_inline_border_only_at_wrap(self):
        api = SimpleNamespace(Region=lambda a, b=None: (a, b), PhantomSet=Mock(),
                              NO_UNDO=1, HIDE_ON_MINIMAP=2, LAYOUT_INLINE=0)
        with patch.dict(sys.modules, sublime=api):
            from rendering.decorations import Decorations

        view = Mock()
        view.style.return_value = {"background": "#202020"}
        layout = Layout.measure(945, 22, 10, 0, {})
        layer = Decorations(view, "cell")
        # 86 characters fit in the window but infringe the cell padding.
        # The closest caret is one position too far to the right.
        line = Mock()
        line.begin.return_value = 0
        line.end.return_value = 86
        line.empty.return_value = False
        blank = Mock()
        blank.end.return_value = 87
        blank.empty.return_value = True
        view.text_to_layout.side_effect = lambda pt: (55, 22) if pt == 86 and view.add_phantom.called else (45 + pt * 10, 0)
        view.layout_to_text.return_value = 86
        view.substr.return_value = "x" * 32

        for _ in range(2):  # First paint and cached wrap positions.
            view.reset_mock()
            layer.paint(layout, [], [line, blank], "left", "right", "#303030",
                        None, layout, False)
            self.assertEqual(view.add_regions.call_args.args[1], [(86, None), (87, None)])
            self.assertEqual(len(view.add_regions.call_args.kwargs["annotations"]), 2)
            self.assertEqual([c.args[1] for c in view.add_phantom.call_args_list],
                             [(85, None), (85, None)])

    def test_spacer_alone_on_a_row_retries_before_caching(self):
        api = SimpleNamespace(Region=lambda pt, end=None: (pt, end), PhantomSet=Mock(), LAYOUT_INLINE=0)
        with patch.dict(sys.modules, sublime=api):
            from rendering.decorations import Decorations

        view = Mock()
        layer = Decorations(view, "url")
        line = Mock()
        line.begin.return_value = 0
        line.end.return_value = 100
        view.layout_to_text.side_effect = [90, 85]
        view.substr.return_value = "a" * 32
        view.add_phantom.side_effect = [1, 2, 3, 4]

        def position(pt):
            if pt == 100:
                return (195, 22)
            # The first placement leaves the next character two rows down.
            if pt == 86 and view.add_phantom.call_count == 2:
                return (10, 44)
            if pt == 85 and view.add_phantom.call_count == 4:
                return (55, 22)
            return (45 + pt * 10, 0)

        view.text_to_layout.side_effect = position
        layout = Layout.measure(945, 22, 10, 0, {})
        breaks = list(layer.wrap_rows(line, layout, "left", "right", "tail", [], 0))
        self.assertEqual(breaks, [(84, 35)])
        self.assertEqual([c.args[0] for c in view.erase_phantom_by_id.call_args_list], [2, 1])

    def test_incomplete_cached_url_is_remeasured_and_replayed(self):
        api = SimpleNamespace(Region=lambda a, b=None: (a, b), PhantomSet=Mock(),
                              NO_UNDO=1, HIDE_ON_MINIMAP=2, LAYOUT_INLINE=0)
        with patch.dict(sys.modules, sublime=api):
            from rendering.decorations import Decorations

        view = Mock()
        view.style.return_value = {"background": "#202020"}
        layout = Layout.measure(945, 22, 10, 0, {})
        layer = Decorations(view, "mixed")
        line = Mock()
        line.begin.return_value = 0
        line.end.return_value = 200
        line.empty.return_value = False
        layer.geometry = layout
        layer.breaks[0] = [(85, 25)]
        view.add_phantom.side_effect = range(10)
        view.text_to_layout.side_effect = lambda pt: (345, 44) if pt == 200 else (45, 0)
        layer.wrap_rows = Mock(return_value=[(84, 35), (168, 35)])
        for _ in range(2):
            layer.paint(layout, [], [line], "left", "right", "#303030",
                        None, layout, False)
            self.assertEqual(layer.breaks[0], [(84, 35), (168, 35)])
        layer.wrap_rows.assert_called_once()
        self.assertEqual([c.args[0] for c in view.erase_phantom_by_id.call_args_list], [0, 1])
