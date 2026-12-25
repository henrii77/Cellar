"""Notebook surfaces derived from Sublime's resolved editor colors."""

import plistlib


def legacy_layers(data):
    # Some tmTheme files begin with a DOCTYPE, which plistlib won't auto-detect.
    fmt = plistlib.FMT_BINARY if data.startswith(b"bplist") else plistlib.FMT_XML
    return plistlib.loads(data, fmt=fmt)["settings"]


def blend(bg, fg, weight):
    return "#" + "".join(
        "%02x"
        % round(int(bg[i : i + 2], 16) * (1 - weight) + int(fg[i : i + 2], 16) * weight)
        for i in (1, 3, 5)
    )


def luminance(color):
    def linear(i):
        value = int(color[i : i + 2], 16) / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return sum(linear(i) * w for i, w in zip((1, 3, 5), (0.2126, 0.7152, 0.0722)))


def palette(style):
    bg, fg = style["background"][:7], style["foreground"][:7]
    # Keep the source close to its original syntax background, even at pure black/white.
    if luminance(bg) > luminance(fg):
        source = blend(bg, "#ffffff", 0.45)
        canvas = blend(bg, fg, 0.065)
    else:
        source = blend(bg, "#000000", 0.23)
        canvas = blend(source, fg, 0.065)
    accent = style.get("accent") or style.get("bluish") or fg
    # A faint theme accent can disappear in the gutter, especially in light schemes.
    gutter = luminance(canvas)
    for weight in (0, 0.2, 0.4, 0.6, 0.8, 1):
        stripe = blend(accent, fg, weight)
        low, high = sorted((gutter, luminance(stripe)))
        if (high + 0.05) / (low + 0.05) >= 3:
            break
    return source, canvas, stripe
