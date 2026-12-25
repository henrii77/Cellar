"""Cached minihtml primitives."""

import base64
import functools
import struct
import zlib


@functools.lru_cache(maxsize=512)
def solid_image(width, height, fill, border=None):
    """A solid rectangle, optionally with the top and sides of a code frame."""

    def chunk(tag, b):
        return struct.pack(">I", len(b)) + tag + b + struct.pack(">I", zlib.crc32(tag + b))

    pixel = bytes.fromhex(fill[1:7])
    if border and width > 1:
        color = bytes.fromhex(border[1:7])
        first = color * width
        row = color + pixel * (width - 2) + color
    else:
        first = row = pixel * width
    # Each PNG row starts with filter type zero.
    pixels = bytes(1) + first + (bytes(1) + row) * (height - 1)
    data = (
        bytes.fromhex("89504e470d0a1a0a")
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )
    return '<img width="%s" height="%s" src="data:image/png;base64,%s">' % (
        width,
        height,
        base64.b64encode(data).decode(),
    )


def execution_badge(cell, running=False, queued=False, failed=False):
    count = cell.get("execution_count")
    outputs = cell.get("outputs", [])
    number = str(count) if isinstance(count, int) else "–"
    color = "color(var(--foreground) alpha(0.62))"
    if running:
        label, color = "[*] Running", "var(--bluish)"
    elif queued:
        label = "[…] Queued"
    elif failed or any(out.get("output_type") == "error" for out in outputs):
        label, color = f"[{number}] ✕", "var(--redish)"
    elif count is not None:
        label, color = f"[{number}] ✓", "var(--greenish)"
    elif outputs:
        label = "[–] Saved output"
    else:
        label = "[&nbsp;]"
    return f'<span style="font-size:0.78rem;color:{color}">{label}</span>'
