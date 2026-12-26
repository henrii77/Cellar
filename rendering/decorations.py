"""Sublime drawing operations scoped to a single cell."""

import sublime

from .images import solid_image
from .layout import INLINE, wrap_position

R = sublime.Region


def rect(width, height, color):
    return solid_image(width, height, color) if width > 0 else ""


class Decorations:
    def __init__(self, view, key):
        self.view = view
        self.name = "subl_book.paint." + key
        self.panels = sublime.PhantomSet(view, self.name)
        self.wrap = self.name + ".wrap"
        self.ends = self.name + ".ends"
        self.base = []
        self.geometry = None
        self.breaks = {}
        self.extra = 0

    def reset(self):
        self.view.erase_phantoms(self.wrap)
        self.view.erase_phantoms(self.ends)
        self.view.erase_regions(self.name)
        self.view.erase_regions(self.name + ".fold")

    def dispose(self):
        self.reset()
        self.panels.update([])

    def paint(
        self, layout, panels, lines, spacer, stroke, color, annotation_ends, fold, geometry, moving
    ):
        self.reset()
        if geometry != self.geometry:
            self.geometry = geometry
            self.breaks.clear()
        self.base = panels
        self.extra = 0
        self.panels.update(panels)
        if fold:
            self.view.add_regions(
                self.name + ".fold",
                [fold],
                "region.subl_book.canvas",
                flags=sublime.NO_UNDO | sublime.DRAW_NO_OUTLINE | sublime.HIDE_ON_MINIMAP,
            )
            return
        tail = rect(layout.tail, layout.height, color)
        fallback = []
        for row, line in enumerate(lines):
            if moving and line.size() < layout.columns:
                # Keep continuation margins for long lines during a drag.
                fallback.append(R(line.end()))
                continue
            if not line.empty():
                if row not in self.breaks:
                    self.breaks[row] = list(self.wrap_rows(line, layout, spacer, stroke, tail))
                else:
                    for offset, gap in self.breaks[row]:
                        pt = line.begin() + offset
                        if gap is not None:
                            self.close_row(self.wrap, pt, gap, stroke, tail)
                        self.view.add_phantom(self.wrap, R(pt), spacer, sublime.LAYOUT_INLINE)
            end = line.end()
            gap = layout.right - round(self.view.text_to_layout(end)[0])
            if gap < 0 or layout.tail < 0 or end in annotation_ends:
                fallback.append(R(end))
            else:
                self.close_row(self.ends, end, gap, stroke, tail)
        if fallback:
            margin = rect(layout.margin - INLINE - 1, layout.height, color)
            background = self.view.style()["background"]
            annotation = f'<body style="background-color:{background}">{stroke}{margin}</body>'
            self.view.add_regions(
                self.name,
                fallback,
                flags=sublime.NO_UNDO | sublime.HIDE_ON_MINIMAP,
                annotations=[annotation] * len(fallback),
                annotation_color=background,
            )

    def close_row(self, group, point, gap, stroke, tail):
        body = f'<body style="padding-left:{gap}px">{stroke}{tail}</body>'
        self.view.add_phantom(group, R(point), body, sublime.LAYOUT_INLINE)

    def wrap_rows(self, line, layout, spacer, stroke, tail):
        v = self.view
        height, em, right = layout.height, layout.em, layout.right
        if layout.inner < 2 * em:
            return
        point = line.begin()
        y = v.text_to_layout(point)[1] + height
        # A spacer changes the next wrap, so measure rows in display order.
        while y <= v.text_to_layout(line.end())[1]:
            start = v.layout_to_text((0, y + height / 2))
            if not point < start < line.end():
                break
            x, previous_y = v.text_to_layout(start)
            if x > right and previous_y < y:
                limit = v.layout_to_text((right - em, y - height / 2))
                if point < limit < start:
                    prefix = v.substr(R(max(point, limit - 32), limit))
                    start = wrap_position(prefix, limit)
                    x, previous_y = v.text_to_layout(start)
            point = start
            gap = round(right - x) if previous_y < y and x <= right else None
            if gap is not None:
                self.close_row(self.wrap, start, gap, stroke, tail)
            yield start - line.begin(), gap
            v.add_phantom(self.wrap, R(start), spacer, sublime.LAYOUT_INLINE)
            y += height

    def fill_viewport(self, footer_point):
        # Account for the previous extension without removing unchanged panels.
        extra = max(
            0,
            self.extra + int(self.view.viewport_extent()[1]) - int(self.view.layout_extent()[1]),
        )
        if extra == self.extra:
            return
        self.extra = extra
        last = self.base[-1]
        fill = f'<div style="font-size:1px;padding-top:{extra}px"></div>' if extra else ""
        body = last.content.rsplit("</body>", 1)[0] + fill + "</body>"
        # A preceding edit may have moved the footer since the last paint.
        current = self.view.query_phantoms([p.id for p in self.panels.phantoms])
        panels = [
            sublime.Phantom(r, p.content, p.layout, p.on_navigate)
            for p, r in zip(self.base[:-1], current)
            if r.a >= 0
        ]
        panels.append(sublime.Phantom(R(footer_point), body, last.layout, last.on_navigate))
        self.panels.update(panels)
