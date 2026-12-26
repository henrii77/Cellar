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
        self.base = []
        self.geometry = None
        self.breaks = {}
        self.extra = 0

    def reset(self):
        self.view.erase_phantoms(self.wrap)
        self.view.erase_regions(self.name)
        self.view.erase_regions(self.name + ".fold")

    def dispose(self):
        self.reset()
        self.panels.update([])

    def paint(self, layout, panels, lines, spacer, stroke, color, fold, geometry, moving):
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
        # Sublime groups annotations on the last visual row of each line.
        # Only earlier rows need inline borders and continuation spacers.
        anchors = [R(line.end()) for line in lines]
        for row, line in enumerate(lines):
            if line.empty() or (moving and line.size() < layout.columns):
                continue
            cached = self.breaks.get(row)
            if cached == []:
                continue
            ids = []
            # A later spacer can move an earlier break on a long URL.
            # Check the finished line, including when replaying cached breaks.
            for reserve in (0, layout.em, 2 * layout.em):
                if cached is None:
                    breaks = list(self.wrap_rows(line, layout, spacer, stroke, tail, ids, reserve))
                else:
                    breaks = cached
                    for offset, gap in breaks:
                        pt = line.begin() + offset
                        if gap is not None:
                            ids.append(self.close_row(pt, gap, stroke, tail))
                        ids.append(self.view.add_phantom(self.wrap, R(pt), spacer, sublime.LAYOUT_INLINE))
                if self.valid_wraps(line, breaks, layout):
                    self.breaks[row] = breaks
                    break
                self.breaks.pop(row, None)
                cached = None
                if reserve < 2 * layout.em:
                    for phantom in ids:
                        self.view.erase_phantom_by_id(phantom)
                    ids.clear()
        if anchors:
            margin = rect(layout.margin - INLINE - 1, layout.height, color)
            background = self.view.style()["background"]
            annotation = f'<body style="background-color:{background}">{stroke}{margin}</body>'
            self.view.add_regions(
                self.name,
                anchors,
                flags=sublime.NO_UNDO | sublime.HIDE_ON_MINIMAP,
                annotations=[annotation] * len(anchors),
                annotation_color=background,
            )

    def close_row(self, point, gap, stroke, tail):
        body = f'<body style="padding-left:{gap}px">{stroke}{tail}</body>'
        return self.view.add_phantom(self.wrap, R(point), body, sublime.LAYOUT_INLINE)

    def valid_wraps(self, line, breaks, layout):
        if not breaks:
            return True
        end_x, end_y = self.view.text_to_layout(line.end())
        first_y = self.view.text_to_layout(line.begin())[1]
        return (
            end_y - first_y == len(breaks) * layout.height
            and end_x <= layout.right
            and all(gap is not None for _, gap in breaks)
        )

    def wrap_rows(self, line, layout, spacer, stroke, tail, ids, reserve):
        v = self.view
        height, em, right = layout.height, layout.em, layout.right
        if layout.inner < 2 * em:
            return
        point = line.begin()
        y = v.text_to_layout(point)[1] + height
        # A spacer changes the next wrap, so measure rows in display order.
        limit_x = right - layout.padding - reserve
        while True:
            end_x, end_y = v.text_to_layout(line.end())
            if end_y < y and end_x <= limit_x:
                break
            start = v.layout_to_text((0, y + height / 2)) if end_y >= y else line.end()
            if start == line.end() or v.text_to_layout(start)[0] > limit_x:
                limit = v.layout_to_text((limit_x, y - height / 2))
                # layout_to_text rounds to the nearest caret position.
                if limit > point and v.text_to_layout(limit)[0] > limit_x:
                    limit -= 1
                if point < limit < start:
                    prefix = v.substr(R(max(point, limit - 32), limit))
                    start = wrap_position(prefix, limit)
            if not point < start < line.end():
                break
            # On long tokens Sublime can wrap the spacer onto a row of
            # its own. Retry one character earlier before caching the break.
            minimum = max(point + 1, start - 4)
            while True:
                x, previous_y = v.text_to_layout(start)
                gap = round(right - x) if previous_y < y and x <= right else None
                border = self.close_row(start, gap, stroke, tail) if gap is not None else None
                inset = v.add_phantom(self.wrap, R(start), spacer, sublime.LAYOUT_INLINE)
                if v.text_to_layout(start + 1)[1] <= y or start <= minimum:
                    break
                v.erase_phantom_by_id(inset)
                if border is not None:
                    v.erase_phantom_by_id(border)
                start -= 1
            if border is not None:
                ids.append(border)
            ids.append(inset)
            point = start
            yield start - line.begin(), gap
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
