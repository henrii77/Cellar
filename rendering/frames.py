"""Frame timing and viewport priority without editor dependencies."""

from bisect import bisect_right

# Small notebooks keep their native decorations. Larger ones retain a
# sliding window with extra room on either side to absorb short scrolls.
WINDOW_THRESHOLD = 64
PREFETCH = 8
FRAME_MS = 16
IDLE_MS = 64
SETTLE = 0.14
BUDGET = 0.006


class Motion:
    def __init__(self):
        self.size = None
        self.until = 0

    def sample(self, size, now):
        changed = self.size is not None and size != self.size
        if changed:
            self.until = now + SETTLE
        settled = bool(self.until and now >= self.until)
        if settled:
            self.until = 0
        self.size = size
        return changed, settled


def visible_range(parts, start, end, overscan=2):
    def locate(point):
        return max(0, bisect_right(parts, point, key=lambda part: part[1]) - 1)

    return range(
        max(0, locate(start) - overscan), min(len(parts), locate(end) + overscan + 1)
    )


def can_defer_insert(doc, change):
    # Native annotations track ordinary typing. A new row or a moved
    # continuation spacer must be painted before Sublime presents the edit.
    layout = doc.renderer.layout
    if not layout or change.a.pt != change.b.pt or "\n" in change.str:
        return False
    view = doc.view
    line = view.line(change.a.pt)
    x, y = view.text_to_layout(line.end())
    return x <= layout.right - layout.padding and y == view.text_to_layout(line.begin())[1]
