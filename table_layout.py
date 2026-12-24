"""Column pagination and native minihtml DataFrame previews."""

from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from textwrap import wrap
from unicodedata import east_asian_width, combining


class _Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.active = False
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.active = True
        elif self.active and tag == "tr":
            self.rows.append([])
        elif self.active and self.rows and tag in ("td", "th"):
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "table":
            self.active = False
        elif tag in ("td", "th") and self.cell is not None:
            self.rows[-1].append(" ".join("".join(self.cell).split()))
            self.cell = None


def _shade(bg, fg, weight):
    return "#" + "".join(
        "%02x" % round(int(bg[i : i + 2], 16) * (1 - weight) + int(fg[i : i + 2], 16) * weight)
        for i in (1, 3, 5)
    )


def column_page(minimum, budget, gap, anchor, pin_index):
    """Keep the requested data column visible when the viewport changes."""
    pin = int(pin_index and len(minimum) > 1 and minimum[0] + gap + max(minimum[1:]) <= budget)
    count = len(minimum) - pin
    anchor = min(max(anchor, 0), count - 1)
    start = 0
    while True:
        used = minimum[0] + gap if pin else 0
        end = start
        while end < count and end - start < 32 - pin:
            w = minimum[end + pin]
            if end > start and used + w > budget:
                break
            used += w + gap
            end += 1
        if end > anchor:
            break
        previous, start = start, end
    indices = list(range(pin)) + list(range(start + pin, end + pin))
    page = None
    if start or end < count:
        page = dict(
            first=start + 1,
            last=end,
            total=count,
            prev=previous if start else None,
            next=end if end < count else None,
        )
    return indices, page


def page_controls(page, output):
    if not page:
        return ""

    def arrow(direction, symbol):
        target = page[direction]
        if target is None:
            return '<span style="color:color(var(--foreground) a(0.35))">' + symbol + "</span>"
        return f'<a href="columns-{output}-{target}">{symbol}</a>'

    label = "Columns {first}–{last} of {total}".format(**page)
    return (
        '<div style="font-size:0.85rem;padding:0 0 0.4rem 0">'
        + arrow("prev", "◀")
        + "&nbsp;&nbsp;"
        + label
        + "&nbsp;&nbsp;"
        + arrow("next", "▶")
        + "</div>"
    )


@lru_cache(maxsize=48)
def table_preview(raw, width_px, em, bg, fg, anchor=0):
    # Leave complex or oversized outputs to the isolated image renderer.
    if len(raw) > 128000 or raw.lower().count("<table") != 1:
        return None
    parser = _Rows()
    try:
        parser.feed(raw)
        parser.close()
    except (ValueError, AssertionError):
        return None
    rows = parser.rows
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        return None
    n = len(rows[0])
    if len(rows) > 15:
        rows = rows[:11] + [["…"] * n] + rows[-3:]
    if any(
        east_asian_width(ch) in ("W", "F") or combining(ch)
        for row in rows
        for val in row
        for ch in val
    ):
        return None
    widths = [max(2, min(36, max(map(len, col)))) for col in zip(*rows)]
    numeric = [
        all(
            v.replace(".", "", 1).replace(",", "").lstrip("-+").isdigit()
            or v in ("", "…", "...", "NaN", "None")
            for v in col
        )
        for col in zip(*rows[1:])
    ]
    if not numeric:
        numeric = [False] * n
    columns = int(width_px / max(1, em * 0.92))
    minimum = [w if numeric[j] else min(w, max(len(rows[0][j]), 7)) for j, w in enumerate(widths)]
    # Leave a space on either side of a one-pixel rule.
    gap = 2 + 1 / max(1, em * 0.92)
    indices, page = column_page(minimum, columns - 2, gap, anchor, rows[0][0] == "")
    n = len(indices)
    rows = [[row[j] for j in indices] for row in rows]
    numeric = [numeric[j] for j in indices]
    budget = max(1, int(columns - gap * (n - 1) - 2))
    widths = [min(widths[j], budget) for j in indices]
    minimum = [minimum[j] for j in indices]
    while sum(widths) > budget:
        shrink = [j for j in range(n) if widths[j] > minimum[j]]
        if not shrink:
            return None
        widths[max(shrink, key=widths.__getitem__)] -= 1
    chars = sum(widths) + gap * (n - 1) + 2
    right = max(0, int(width_px - chars * em * 0.9))
    divider = _shade(bg, fg, 0.24)
    padding = "0.27rem"
    out = []
    for i, row in enumerate(rows):
        parts = []
        for j, (value, width) in enumerate(zip(row, widths)):
            lines = wrap(
                value, width=width, max_lines=2, placeholder="…", break_on_hyphens=False
            ) or [""]
            parts.append(lines)
        rendered = []
        height = max(map(len, parts))
        for line in range(height):
            # Inline borders do not affect row height. Overlap the preceding
            # line slightly to cover minihtml's fractional pixel rounding.
            top = "1px" if line else ("0.35rem" if i else padding)
            bottom = padding if line == height - 1 else "0"
            separator = (
                f'&nbsp;<span style="border-left:1px solid {divider};'
                f'padding:{top} 0 {bottom} 0">&nbsp;</span>'
            )
            values = []
            for j, (lines, width) in enumerate(zip(parts, widths)):
                value = lines[line] if line < len(lines) else ""
                padded = value.rjust(width) if numeric[j] else value.ljust(width)
                values.append(escape(padded).replace(" ", "&nbsp;"))
            rendered.append("&nbsp;" + separator.join(values) + "&nbsp;")
        color = _shade(bg, fg, 0.135 if not i else 0.055 if i % 2 == 0 else 0)
        weight = "bold" if not i else "normal"
        out.append(
            f'<div style="background-color:{color};font-weight:{weight};padding:{padding} 0;margin:0">'
            + "<br>".join(rendered)
            + "</div>"
        )
    return (
        f'<div style="font-family:monospace;font-size:0.9rem;margin:0 {right}px 0 0">'
        + "".join(out)
        + "</div>",
        page,
    )
