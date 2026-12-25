"""Pixel geometry shared by Markdown, native text, outputs and cell frames."""

from dataclasses import dataclass
from math import ceil

# Sublime adds this much space on either side of an inline phantom.
INLINE = 5
# The canvas body uses a negative right margin to overlap the native inset.
CANVAS_OVERLAP = INLINE + 1


def pixels(value, default):
    return max(0, int(value)) if isinstance(value, int) and not isinstance(value, bool) else default


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    em: float
    top: int
    margin: int
    padding: int
    fold: int
    border: bool
    stripe: bool

    @classmethod
    def measure(cls, width, height, em, fold_width, settings):
        width = max(1, int(width))
        margin = min(width // 4, pixels(settings.get("cell_margin"), 24))
        padding = min(width // 6, pixels(settings.get("cell_padding"), 16))
        return cls(
            width,
            max(1, round(height)),
            max(1, em),
            pixels(settings.get("notebook_top_padding"), 24),
            margin,
            max(INLINE, padding),
            ceil(fold_width),
            bool(settings.get("cell_border", True)),
            settings.get("active_cell_indicator", "stripe") == "stripe",
        )

    @property
    def frame(self):
        return max(1, self.width - 2 * self.margin)

    @property
    def inner(self):
        return max(1, self.frame - 2 * (self.padding + 1))

    @property
    def columns(self):
        return max(1, int(self.inner / self.em) - 2)

    @property
    def origin(self):
        return self.margin + self.fold

    @property
    def text_left(self):
        return self.origin + self.padding + 1

    @property
    def total(self):
        return self.width + self.fold

    @property
    def right(self):
        return self.total - self.margin - 1

    @property
    def tail(self):
        # Automatic wrapping needs room for a caret beyond the decoration.
        return self.margin - INLINE - 1 - ceil(self.em)

    @property
    def preview_width(self):
        # Reserve the caret and both inline insets once. The negative CSS
        # margin already removes part of the painted width from the row.
        available = self.width - 2 * INLINE - ceil(self.em) - 1
        return max(1, available + CANVAS_OVERLAP)

    @property
    def preview_content_width(self):
        return max(
            1,
            min(self.output_width - 16, self.preview_width - 2 * (self.margin + self.padding + 1)),
        )

    @property
    def output_width(self):
        return max(1, self.right - self.text_left - INLINE - 11)

    @property
    def ruler(self):
        center = self.total + INLINE - self.margin / 2
        return [[center / self.em, "solid", self.margin]] if self.margin else []

    @property
    def stripe_left(self):
        return self.fold + self.margin // 2

    @property
    def stripe_width(self):
        return min(3, self.origin - self.stripe_left) if self.stripe else 0


def wrap_position(prefix, limit):
    """Choose a word break, falling back to a hard break for wide tokens."""
    cut = prefix.rfind(" ")
    return limit if cut < 0 else limit - len(prefix) + cut + 1
