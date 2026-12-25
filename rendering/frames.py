"""Frame timing and viewport priority without editor dependencies."""

from bisect import bisect_right

FRAME_MS = 16
IDLE_MS = 32
SETTLE = 0.14
BUDGET = 0.006


class Motion:
    def __init__(self):
        self.wrap = None
        self.defer = False
        self.cost = 0.0
        self.size = None
        self.until = 0

    def hold_wrap(self, settings, width, em):
        # Keep native soft wrapping from laying out every inline decoration
        # again on each mouse move. Leave explicit user wrap widths alone.
        if self.wrap is None and not settings.get("wrap_width"):
            self.wrap = max(1, int(width / em))
            settings.set("wrap_width", self.wrap)

    def release_wrap(self, settings):
        if self.wrap is not None and settings.get("wrap_width") == self.wrap:
            settings.set("wrap_width", 0)
        self.wrap = None

    def interval(self, elapsed_ms):
        # Smooth out single slow frames. Leave time for input between expensive draws.
        self.cost = 0.7 * self.cost + 0.3 * elapsed_ms
        return min(50, max(FRAME_MS, round(self.cost * 1.25)))

    def sample(self, size, now, live=True):
        changed = self.size is not None and size != self.size
        if changed and (not live or self.until or size[0] != self.size[0]):
            self.until = now + SETTLE
        settled = bool(self.until and now >= self.until)
        if settled:
            self.until = 0
        self.defer = bool(self.until and not live)
        self.size = size
        return changed, settled


def visible_range(parts, start, end, overscan=2):
    def locate(point):
        return max(0, bisect_right(parts, point, key=lambda part: part[1]) - 1)

    return range(max(0, locate(start) - overscan), min(len(parts), locate(end) + overscan + 1))
