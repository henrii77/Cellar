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
        view.text_to_layout.side_effect = lambda pt: (45 + pt * 10, 0)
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
