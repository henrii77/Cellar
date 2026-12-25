"""Explicit line breaks for Sublime block phantoms, which size to their contents."""

import re
from functools import lru_cache
from html import escape
from unicodedata import combining, east_asian_width


def _width(ch):
    if combining(ch):
        return 0
    return 2 if east_asian_width(ch) in ("W", "F") else 1


@lru_cache(maxsize=96)
def wrap_text(value, columns):
    """Wrap raw output before escaping it for minihtml."""
    data = value.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    limit = max(1, columns)
    parts = []
    column = 0
    for token in re.findall(r"\n| +|[^ \n]+", data):
        if token == "\n":
            parts.append("<br>")
            column = 0
            continue
        if column and not token.startswith(" ") and column + sum(map(_width, token)) > limit:
            parts.append("<br>")
            column = 0
        for ch in token:
            width = _width(ch)
            if width and column + width > limit:
                parts.append("<br>")
                column = 0
            parts.append("&nbsp;" if ch == " " else escape(ch))
            column += width
    return "".join(parts)


def wrap_token(value, columns, link=False):
    """Budget proportional Markdown glyphs in half-columns, preserving link text."""
    limit = 2 * max(1, columns)
    lines = []
    start = 0
    while start < len(value):
        used = 0
        stop = start
        boundary = None
        while stop < len(value):
            ch = value[stop]
            units = 2 * _width(ch)
            if units == 2:
                if ch in "WMwm@%&":
                    units = 4
                elif ch.isupper() or ch.isdigit() or ch in "abcdeghnopquvxyz#=+":
                    units = 3
            if used + units > limit and stop > start:
                break
            used += units
            stop += 1
            if link and ch in "/?&#=" and used >= limit // 3:
                boundary = stop
        if stop < len(value) and boundary:
            stop = boundary
        lines.append(escape(value[start:stop]))
        start = stop
    return "<br>".join(lines)
