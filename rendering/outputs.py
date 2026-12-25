"""Cache worker previews by content, track dependencies by cell."""

import hashlib
import html
import json
import re

from ..table_layout import page_controls
from ..text_layout import wrap_text

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
esc = html.escape


def link(action, label):
    return '<a href="' + esc(action) + '">' + esc(label) + "</a>"


def short(s, columns):
    return wrap_text(ANSI.sub("", s[:6000]) + ("…" if len(s) > 6000 else ""), columns)


CSS = """<style>
body{margin:0;padding:0;color:var(--foreground)}
a{color:var(--bluish);text-decoration:none}
b{color:var(--greenish)}
div.result{padding:0.65rem 0;margin:0}
div.error{border-left:2px solid var(--redish)}
pre{margin:0;font-family:monospace}
</style>"""


def dimensions(width, height, available):
    shown = max(1, min(width, available))
    return f'width="{shown}" height="{max(1, round(shown * height / width))}"'


class Outputs:
    def __init__(self, session, index):
        self.session = session
        self.index = index
        self.cache = {}
        self.dependencies = {}
        self.table_anchors = {}
        self.table_images = {}
        self.images = {}

    def forget(self, key):
        self.dependencies.pop(key, None)
        self.images.pop(key, None)
        for mapping in (self.table_anchors, self.table_images):
            for slot in list(mapping):
                if slot[0] == key:
                    del mapping[slot]

    def collect(self):
        used = set().union(*self.dependencies.values())
        self.cache = {k: value for k, value in self.cache.items() if k in used}

    def complete(self, message):
        key = message["key"]
        if key not in self.cache:
            return
        self.cache[key] = message
        self.index.dirty.update(k for k, deps in self.dependencies.items() if key in deps)

    def preview(self, owner, op, **kw):
        key = hashlib.sha256(json.dumps(kw).encode()).hexdigest()
        self.dependencies.setdefault(owner, set()).add(key)
        if key not in self.cache:
            self.cache[key] = None
            self.session.worker.send(op, key=key, **kw)
        return self.cache[key] or {}

    def resized(self, key, width, body):
        # Only substitute the dimensions of images we generated. Avoid decoding,
        # hashing or re-parsing embedded image data on each frame.
        chunks = []
        previous = 0
        for start, stop, natural, height in self.images.get(key, ()):
            attrs = dimensions(natural, height, width)
            if attrs != body[start:stop]:
                chunks.extend((body[previous:start], attrs))
                previous = stop
        if not chunks:
            return body
        chunks.append(body[previous:])
        return "".join(chunks)

    def render(self, k, outputs, theme, layout):
        columns = layout.columns
        sections = []
        images = self.images[k] = []
        length = 0
        for j, out in enumerate(outputs[:40]):
            raw = out.get("data", {}).get("text/html")
            slot = (k, j)
            if raw:
                anchor = self.table_anchors.get(slot, 0)
                item = self.preview(
                    k,
                    "render",
                    output=out,
                    theme=dict(theme, anchor=anchor, em=layout.em),
                )
                # Keep the previous page in place while the worker draws its replacement.
                if item:
                    self.table_images[slot] = item
                else:
                    item = self.table_images.get(slot)
            else:
                item = self.preview(k, "render", output=out)
            if not item:
                continue
            attrs = None
            if "table" in item:
                content = item["table"]
            elif "image" in item:
                scale = 0.5 if "caption" in item else 1
                natural = max(1, int(item["width"] * scale))
                height = item["height"] * natural / item["width"]
                attrs = dimensions(natural, height, theme["width"])
                content = f'<img {attrs} src="data:image/png;base64,{item["image"]}">'
                if item.get("caption"):
                    content += "<br>" + wrap_text(item["caption"], columns)
            else:
                content = "<pre>" + short(item.get("text", ""), columns) + "</pre>"
                if len(item.get("text", "")) > 6000:
                    content += "<br>" + link("copy-" + str(j), "Copy full output")
            sections.append(
                '<div class="result'
                + (" error" if item.get("error") else "")
                + '">'
                + page_controls(item.get("page"), j)
                + content
                + "</div>"
            )
            if attrs:
                start = length + sections[-1].index(attrs)
                images.append((start, start + len(attrs), natural, height))
            length += len(sections[-1])
        if len(outputs) > 40:
            sections.append(
                '<div class="result">Showing first 40 outputs. All outputs are saved.</div>'
            )

        return "".join(sections)
