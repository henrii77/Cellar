"""Cellar • Jupyter notebooks for Sublime Text 4."""

import base64
import functools
import hashlib
import html
import json
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import threading
import uuid
import zlib
from pathlib import Path

import sublime
import sublime_plugin

from .markdown_preview import STYLE as MARKDOWN_STYLE, fill_equations, render_markdown
from .notebook_colors import blend, legacy_layers, palette
from .table_layout import page_controls, table_preview
from .text_layout import wrap_text
from .model import Model, blank, text

ROOT = Path(__file__).parent
HOME = ROOT.parent.parent / "Cellar"
ENV = HOME / "environment"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
READY = ENV / "cellar-ready-v1"
BOOKS = {}
WAITING = []
SIDE_MARGIN = 24
STRIPE_WIDTH = 3
STRIPE_LEFT = 12
# Sublime adds five pixels on either side of an inline phantom and
# reserves five pixels after a right-aligned annotation.
INLINE_MARGIN = 5
CELL_PADDING = 16
SETTING = "Cellar.sublime-settings"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
R = sublime.Region
esc = html.escape


def pref(name, default=None):
    return sublime.load_settings(SETTING).get(name, default)


def sha(path):
    return (
        hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if path and Path(path).exists()
        else None
    )


def find_program(name):
    return shutil.which(name) or next(
        (
            str(Path(d).expanduser() / name)
            for d in ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
            if (Path(d).expanduser() / name).is_file()
        ),
        None,
    )


def ensure(callback):
    if READY.exists() and PY.exists():
        callback()
        return
    if WAITING:
        WAITING.append(callback)
        return
    if not sublime.ok_cancel_dialog(
        "Create a private Cellar environment and download Jupyter, pandas, Matplotlib and display dependencies? Your project environments stay unchanged.",
        "Set Up",
        "Cellar",
    ):
        return
    WAITING.append(callback)
    sublime.status_message("Cellar • Installing notebook tools…")

    def install():
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            uv = find_program("uv")
            py = find_program("python3") or find_program("python")
            cmd = [py, "-I", str(ROOT / "backend/setup_env.py"), str(ENV)]
            if uv:
                cmd.append(uv)
            with (HOME / "setup.log").open("w") as log:
                subprocess.run(
                    cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, check=True
                )
            sublime.set_timeout(lambda: finish(None))
        except Exception as e:
            sublime.set_timeout(lambda msg=str(e): finish(msg))

    def finish(error):
        pending = WAITING[:]
        WAITING.clear()
        if error:
            sublime.error_message(
                "Cellar setup failed. Retry after checking Python or uv.\n"
                + error
                + "\n"
                + str(HOME / "setup.log")
            )
        else:
            for cb in pending:
                cb()

    threading.Thread(target=install, daemon=True).start()


class Worker:
    def __init__(self, owner):
        self.owner = owner
        self.queue = queue.Queue()
        self.closed = False
        threading.Thread(target=self.read, daemon=True).start()

    def send(self, op, **kw):
        if not self.closed:
            self.queue.put(dict(op=op, **kw))

    def write(self, p):
        try:
            while True:
                t = self.queue.get()
                if t is None:
                    break
                p.stdin.write(json.dumps(t, ensure_ascii=True) + "\n")
                p.stdin.flush()
        except (OSError, ValueError):
            pass
        finally:
            p.stdin.close()

    def read(self):
        reason = "Notebook helper stopped unexpectedly. Reopen the notebook or use Restart Helper."
        try:
            with (HOME / "worker.log").open("a") as log:
                p = subprocess.Popen(
                    [str(PY), "-I", str(ROOT / "backend/worker.py")],
                    cwd=HOME,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=log,
                    text=True,
                    encoding="utf-8",
                )
                threading.Thread(target=self.write, args=(p,), daemon=True).start()
                for line in p.stdout:
                    item = json.loads(line)
                    sublime.set_timeout(lambda item=item: self.deliver(item))
                p.wait()
        except Exception as e:
            reason = str(e)
        if not self.closed:
            self.queue.put(None)
            sublime.set_timeout(lambda: self.deliver(dict(event="lost", message=reason)))

    def deliver(self, item):
        if not self.closed and self.owner.view.is_valid():
            self.owner.receive(item)

    def close(self):
        self.closed = True
        self.queue.put(None)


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


def scheme_key(view):
    prefs = sublime.load_settings("Preferences.sublime-settings")
    mode = sublime.ui_info().get("system", {}).get("style", "dark")
    return (
        prefs.get("color_scheme"),
        mode,
        view.settings().get(mode + "_color_scheme"),
    )


def refresh_scheme(doc):
    view = doc.view
    settings = view.settings()
    doc.scheme_key = scheme_key(view)
    # Remove only our override to read the inherited scheme, including project settings.
    if settings.get("color_scheme", "").startswith("Packages/Cellar/"):
        settings.erase("color_scheme")
    name = settings.get("color_scheme", "")
    if name == "auto":
        name = doc.scheme_key[2] or ""
    style = view.style()
    doc.source_bg = doc.canvas = style["background"]
    doc.marker_color = style["foreground"]
    doc.scheme_files = ()
    doc.table_images.clear()
    try:
        source, canvas, stripe = palette(style)
        scheme = code_scheme(name, source, canvas, stripe)
        if scheme:
            doc.scheme_files = write_schemes(scheme, name)
            doc.source_bg, doc.canvas = source, canvas
            doc.marker_color = stripe
            apply_scheme(view)
            # New resources may take a moment to enter Sublime's package index.
            if settings.get("color_scheme") not in doc.scheme_files:
                original = settings.get("color_scheme")

                def ready():
                    if view.is_valid() and settings.get("color_scheme") == original:
                        apply_scheme(view)
                        doc.schedule()

                sublime.set_timeout(ready, 350)
    except Exception as e:
        print("Cellar theme:", e)


def code_scheme(name, source, bg, stripe):
    scheme = dict(name="Cellar Notebook", variables={}, globals={}, rules=[])
    if name.endswith(".tmTheme"):
        path = name if "/" in name else sublime.find_resources(name)[-1]
        layers = legacy_layers(sublime.load_binary_resource(path))
        scheme["globals"].update(layers[0]["settings"])
        for layer in layers[1:]:
            if layer.get("scope"):
                rule = dict(layer["settings"], scope=layer["scope"])
                if "fontStyle" in rule:
                    rule["font_style"] = rule.pop("fontStyle")
                scheme["rules"].append(rule)
    elif name.endswith(".sublime-color-scheme"):
        resources = sublime.find_resources(os.path.basename(name))
        if not resources:
            return
        for path in resources:
            layer = sublime.decode_value(sublime.load_resource(path))
            for key in ("variables", "globals"):
                scheme[key].update(layer.get(key, {}))
            scheme["rules"].extend(layer.get("rules", []))
    else:
        return
    scheme["globals"].update(
        background=source,
        rulers=bg,
        # Match the output panels and gaps between cells.
        gutter=bg,
        line_highlight=blend(bg, source, 0.45),
        line_diff_added=stripe,
        line_diff_modified=stripe,
        fold_marker=source,
    )
    scheme["rules"].append(dict(scope="region.cellar.canvas", foreground=bg, background=bg))
    return scheme


def write_schemes(scheme, base):
    # Sublime merges same-named schemes across packages, even when the view
    # selects a full resource path. Isolate each build and project theme.
    identity = f"{ROOT.name}:regions:{base}"
    suffix = hashlib.sha256(identity.encode()).hexdigest()[:12]
    paths = []
    for name in ("CellarLocal", "CellarNavigation"):
        if name == "CellarNavigation":
            scheme["globals"].update(
                line_highlight=scheme["globals"]["gutter"],
                caret="#00000000",
                block_caret="#00000000",
                block_caret_border="#00000000",
            )
        dest = ROOT / f"{name}-{suffix}.hidden-color-scheme"
        paths.append("Packages/Cellar/" + dest.name)
        data = json.dumps(scheme)
        if not dest.exists() or dest.read_text() != data:
            dest.write_text(data)
    return tuple(paths)


def apply_scheme(view):
    if not view.is_valid():
        return
    doc = BOOKS.get(view.id())
    if doc and doc.scheme_files:
        path = doc.scheme_files[bool(view.settings().get("cellar_command"))]
        if sublime.find_resources(os.path.basename(path)):
            view.settings().set("color_scheme", path)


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


class Notebook:
    def __init__(self, view, book, path, digest):
        self.view = view
        self.model = Model(book)
        self.path = path
        self.digest = digest
        self.worker = Worker(self)
        self.phantoms = sublime.PhantomSet(view, "cellar")
        self.cache = {}
        self.markdown_previews = {}
        self.table_anchors = {}
        self.table_images = {}
        self.display = {}
        self.choice = None
        self.state = "Stopped"
        self.busy = 0
        self.running = None
        self.queued = set()
        self.failed = set()
        self.pending = None
        self.revision = 0
        self.saved = 0 if path else -1
        self.saving = False
        self.closing = False
        self.invalid = ""
        self.structural = set()
        self.known = set(self.model.keys())
        self.redraw = False
        self.recovery = HOME / "recovery" / (uuid.uuid4().hex + ".json")
        self.folded = set()
        self.muting = False

    def notebook_gutter(self):
        self.view.settings().set("line_numbers", False)
        gutter = pref("notebook_gutter", False)
        self.view.settings().set("gutter", gutter)
        self.view.settings().set("mini_diff", gutter and pref("keyboard") == "jupyter")
        self.view.settings().set("fold_buttons", False)
        # Move the leading transparent inset of inline phantoms off the canvas.
        self.fold_inset = 0
        self.view.settings().set("margin", -INLINE_MARGIN)
        self.view.settings().set("scroll_past_end", False)

    def set_notebook_path(self):
        settings = self.view.settings()
        settings.set("cellar_path", self.path or "")
        # A virtual .py URI lets Pyrefly resolve local imports without a disk copy.
        name = Path(self.path).stem if self.path else "untitled"
        virtual = Path(self.folder()) / f"{name}_cellar_{self.view.id()}.py"
        settings.set("lsp_uri", virtual.as_uri().replace("file:", "cellar:", 1))

    def init(self):
        v = self.view
        if not BOOKS:
            sublime.set_timeout(refresh_layout, 500)
        BOOKS[v.id()] = self
        self.notebook_gutter()
        v.set_scratch(True)
        v.settings().set("cellar", True)
        v.settings().set("translate_tabs_to_spaces", True)
        v.settings().set("tab_size", 4)
        v.settings().set("word_wrap", True)
        v.settings().set("wrap_width", 0)
        v.assign_syntax("Packages/Cellar/Cellar.sublime-syntax")
        refresh_scheme(self)
        v.settings().set("highlight_line", False)
        v.settings().set("draw_indent_guides", False)
        v.settings().set("line_padding_top", 0)
        v.settings().set("line_padding_bottom", 0)
        if pref("keyboard") == "jupyter":
            v.run_command("cellar_mode", dict(nav=True))
        self.replace(self.model.keys(), self.model.keys()[0])
        # LSP reads the syntax and projects code regions when the URI changes.
        self.set_notebook_path()
        v.clear_undo_stack()
        self.draw()

    def replace(self, keys, target):
        v = self.view
        viewport = v.viewport_position()
        old = self.model.parts if v.size() else []
        body = self.model.compose(keys)
        new = self.model.parts

        # Keep unchanged cells, their folds and output anchors in the buffer.
        first = last = 0
        limit = min(len(old), len(new))
        while first < limit and old[first][0] == new[first][0]:
            first += 1
        while last < limit - first and old[-1 - last][0] == new[-1 - last][0]:
            last += 1

        def span(parts, size):
            if last:
                return parts[first][1], parts[-last][1]
            # At EOF the separator belongs to the changed suffix.
            start = parts[first][1] if first < len(parts) else size
            return max(0, start - 1) if first < len(parts) else start, size

        left, right = span(old, v.size())
        begin, end = span(new, len(body))
        readonly = v.is_read_only()
        self.muting = True
        try:
            v.set_read_only(False)
            if left < right:
                v.unfold(R(left, right))
            v.run_command("cellar_replace", dict(body=body[begin:end], start=left, stop=right))
            self.focus(target, scroll=False)
        finally:
            self.muting = False
            v.set_read_only(readonly)
        if not readonly and v.settings().get("mini_diff"):
            self.clear_marker(body)

        # Refresh decorations before measuring the new cell or scrolling.
        self.align_pending = False
        self.draw()
        v.set_viewport_position(viewport, False)
        self.align_cell()

    def focus(self, k, scroll=True):
        # show() unfolds a region when asked to reveal a point inside it.
        # The end boundary still belongs to this cell and keeps its preview folded.
        _, _, start, end = next(part for part in self.model.parts if part[0] == k)
        pos = end if k in self.markdown_previews else start
        self.view.sel().clear()
        self.view.sel().add(R(pos))
        self.last_caret = pos
        if not scroll:
            return
        if hasattr(self, "active_cell") and self.active_cell != k:
            self.schedule()
        self.view.show(pos, keep_to_left=True)
        if self.view.settings().get("cellar_command"):
            self.align_pending = True
            self.align_cell()

    def align_cell(self):
        v = self.view
        if not v.is_valid() or not v.sel():
            return
        key = self.current()
        _, head, start, end = next(p for p in self.model.parts if p[0] == key)
        top = v.text_to_layout(head)[1]
        bottom = v.text_to_layout(end + 1)[1] + v.line_height()
        height = v.viewport_extent()[1]
        y = v.viewport_position()[1]
        if top < y or bottom > y + height:
            y = (
                top
                if bottom - top > height
                else max(0, min(top, bottom - height) if top >= y else top)
            )
        v.set_viewport_position((0, y), False)

    def current(self):
        return self.model.at(self.view.sel()[0].b if self.view.sel() else 0)

    def body(self):
        return self.view.substr(R(0, self.view.size()))

    def sync(self):
        try:
            body = self.body()
            if not self.view.is_read_only() and self.view.settings().get("mini_diff"):
                self.clear_marker(body)
            spans = (
                (r.begin(), r.end(), key)
                for key in self.model.cells
                for r in self.view.get_regions("cellar.cell." + key)
            )
            self.model.read(body, spans)
            self.invalid = ""
            return True
        except ValueError as e:
            self.invalid = str(e)
            return False

    def clear_marker(self, body=None):
        # Programmatic revert_hunk bypasses command listeners. Never leave a
        # synthetic diff in a writable editor.
        self.view.set_reference_document(self.body() if body is None else body)
        self.marker_state = None

    def modified(self):
        if self.muting:
            return
        self.sync()
        self.changed()

    def changed(self):
        self.revision += 1
        self.status()
        self.schedule()
        revision = self.revision
        sublime.set_timeout(
            lambda: self.backup() if revision == self.revision and self.view.is_valid() else None,
            650,
        )

    def backup(self):
        if self.saved == self.revision:
            self.recovery.unlink(missing_ok=True)
            return
        self.recovery.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.recovery.with_suffix(".tmp")
        with os.fdopen(
            os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "w", encoding="utf-8"
        ) as f:
            json.dump(
                dict(
                    path=self.path,
                    digest=self.digest,
                    book=self.model.export(),
                    body=self.body() if self.invalid else None,
                    keys=self.model.keys(),
                ),
                f,
            )
        os.replace(tmp, self.recovery)

    def status(self):
        label = os.path.basename(self.path) if self.path else "Untitled.ipynb"
        self.view.set_name(("● " if self.saved != self.revision else "") + label)
        self.view.set_status(
            "cellar",
            self.invalid
            or ((self.choice or {}).get("label", "Select Python") + " · " + self.state),
        )

    def schedule(self):
        if not self.redraw:
            self.redraw = True
            sublime.set_timeout(self.draw, 65)

    def preview(self, op, **kw):
        key = hashlib.sha256(json.dumps(kw).encode()).hexdigest()
        self.visible_keys.add(key)
        if key not in self.cache:
            self.cache[key] = None
            self.worker.send(op, key=key, **kw)
        return self.cache[key] or {}

    def edit_markdown(self, key):
        if key not in self.markdown_previews:
            return
        self.markdown_previews.pop(key)
        for k, _, start, end in self.model.parts:
            if k == key:
                self.view.unfold(R(start, end))
                if self.view.is_read_only() and self.current() == key:
                    self.focus(key, scroll=False)
                break
        self.schedule()

    def preview_markdown(self, key):
        source = text(self.model.cells[key]["source"])
        if not source.strip():
            return
        try:
            markup = render_markdown(source, self.preview_columns())
        except ImportError:
            sublime.status_message("Cellar • Install mdpopups with Package Control to preview Markdown")
            return
        except Exception as exc:
            sublime.status_message("Cellar • Markdown preview unavailable: " + str(exc))
            return
        if markup.strip():
            self.markdown_previews[key] = source
            if self.current() == key:
                self.focus(key, scroll=False)
                self.align_pending = True
            self.schedule()

    def layout_metrics(self):
        v = self.view
        # The leading inline inset is scrolled off the left of the canvas.
        width = max(1, int(v.viewport_extent()[0]) - INLINE_MARGIN - self.fold_inset)
        return width, v.line_height(), v.em_width()

    def paint_margin(self):
        # Inline phantoms must leave room for Sublime's caret. A solid ruler
        # fills that space through the full viewport without affecting wrapping.
        width, _, em = self.metrics
        if em > 0 and self.scheme_files:
            center = width + self.fold_inset + INLINE_MARGIN - SIDE_MARGIN / 2
            self.view.settings().set("rulers", [[center / em, "solid", SIDE_MARGIN]])

    def preview_columns(self):
        width, _, em = self.layout_metrics()
        return max(1, int((width - 2 * (SIDE_MARGIN + CELL_PADDING)) / max(1, em)) - 2)

    def draw(self):
        self.redraw = False
        v = self.view
        if not v.is_valid() or BOOKS.get(v.id()) != self:
            return
        self.status()
        if self.invalid:
            v.set_reference_document(self.body())
            self.marker_state = None
            v.erase_phantoms("cellar.ends")
            v.erase_phantoms("cellar.wrap")
            v.erase_regions("cellar.right")
            v.erase_regions("cellar.fold")
            self.wrap_state = None
            self.viewport_height = int(v.viewport_extent()[1])
            self.phantoms.update([])
            return
        result = []
        self.visible_keys = set()
        tables = set()
        style = v.style()
        theme = dict(foreground=style["foreground"], background=self.canvas)
        self.active_cell = self.current()
        # Sublime draws the native fold marker before the first inline
        # decoration. Clip its two columns and compensate in the left padding.
        fold_inset = math.ceil(2 * v.em_width()) if self.markdown_previews else 0
        shifted = fold_inset != self.fold_inset
        if shifted:
            self.fold_inset = fold_inset
            v.settings().set("margin", -INLINE_MARGIN - fold_inset)
        metrics = self.layout_metrics()
        if shifted or metrics != getattr(self, "metrics", None):
            self.metrics = metrics
            self.paint_margin()
        output_inset = SIDE_MARGIN + CELL_PADDING + INLINE_MARGIN + 1
        theme["width"] = max(1, self.metrics[0] - SIDE_MARGIN - output_inset - 12)
        columns = self.preview_columns()
        previews = {}
        if self.markdown_previews:
            def equation(formula, block):
                size = round(v.em_width() * (1.5 if block else 1.25))
                return self.preview("render", output={}, equation=formula,
                                    size=size, color=style["foreground"][:7])

            folds = {(r.begin(), r.end()) for r in v.folded_regions()}
            for key, _, start, end in self.model.parts:
                if key not in self.markdown_previews:
                    continue
                source = text(self.model.cells[key]["source"])
                if source != self.markdown_previews[key] or (
                    key == self.active_cell and not v.is_read_only()
                ):
                    self.edit_markdown(key)
                    continue
                # Fold the leading newline too so the preview occupies the header row.
                region = R(start - 1, end)
                if (start - 1, end) in folds or v.fold(region):
                    previews[key] = fill_equations(
                        render_markdown(source, columns), columns, max(1, theme["width"] - 16),
                        equation,
                    )
            self.markdown_previews = {k: self.markdown_previews[k] for k in previews}

        edge = blend(self.canvas, style["foreground"], 0.18)
        # All cell decorations share one width, including the outer margins.
        frame_width = max(1, self.metrics[0] - 2 * SIDE_MARGIN)
        height = max(1, round(v.line_height()))
        stroke = solid_image(1, height, edge)
        padding = solid_image(CELL_PADDING - INLINE_MARGIN, height, self.source_bg)
        outside = solid_image(SIDE_MARGIN, height, self.canvas)
        plain = solid_image(SIDE_MARGIN + fold_inset, height, self.canvas)
        marked = (
            solid_image(STRIPE_LEFT + fold_inset, height, self.canvas)
            + solid_image(STRIPE_WIDTH, height, self.marker_color)
            + solid_image(SIDE_MARGIN - STRIPE_LEFT - STRIPE_WIDTH, height, self.canvas)
        )
        header = solid_image(frame_width, height, self.source_bg, edge)
        canvas_style = f"background-color:{self.canvas};margin-right:-{INLINE_MARGIN + 1}px"

        def with_stripe(body, active):
            if not active:
                return body
            return (
                f'<div style="margin-left:{STRIPE_LEFT + fold_inset}px;border-left:{STRIPE_WIDTH}px solid '
                f'{self.marker_color};padding-left:{SIDE_MARGIN - STRIPE_LEFT - STRIPE_WIDTH}px">'
                f'{body}</div>'
            )

        canvas_width = f'<div style="font-size:1px">{solid_image(self.metrics[0] + fold_inset, 1, self.canvas)}</div>'
        inner_width = solid_image(max(1, frame_width - 2 * CELL_PADDING - 2), 1, self.source_bg)
        source_lines = []
        folded = []

        def panel_phantom(pt, content, key):
            def click(href):
                if href.lower().startswith(("https://", "http://")):
                    sublime.run_command("open_url", {"url": href})
                elif href.startswith("copy-"):
                    self.copy(key, int(href[5:]))
                elif href.startswith("columns-"):
                    _, index, anchor = href.split("-")
                    self.table_anchors[key, int(index)] = int(anchor)
                    self.schedule()

            result.append(sublime.Phantom(
                R(pt), f'<body style="{canvas_style}">' + CSS + content + "</body>",
                sublime.LAYOUT_INLINE, click
            ))

        markdown_lines = []

        for k, head, start, end in self.model.parts:
            cell = self.model.cells[k]
            code = cell["cell_type"] == "code"
            selected = k == self.active_cell and v.is_read_only()
            active = k == self.active_cell and not v.settings().get("gutter")
            inset = 0 if active else SIDE_MARGIN + fold_inset
            if k in previews:
                # Keep the text aligned with source even without the 1px frame.
                preview = (
                    f'<div class="cellmd" style="margin:0 {SIDE_MARGIN}px 0 {inset}px;'
                    f'padding:{CELL_PADDING + 1}px">{previews[k]}</div>'
                )
                panel_phantom(head, MARKDOWN_STYLE + with_stripe(preview, active) + canvas_width, k)
                folded.append(R(head, end))
                # The native fold indicator takes two columns on the next row.
                marker_width = round(2 * v.em_width())
                remaining = max(
                    1, self.metrics[0] + fold_inset - marker_width
                    - INLINE_MARGIN - 1 - math.ceil(v.em_width()),
                )
                spacer = solid_image(remaining, height, self.canvas)
                result.append(sublime.Phantom(R(end), f"<body>{spacer}</body>", sublime.LAYOUT_INLINE))
            if selected and v.settings().get("gutter"):
                # The scratch view's native change stripe covers every visual
                # row, including soft wraps. Only the reference omits the cell.
                state = (k, v.change_count())
                if state != getattr(self, "marker_state", None):
                    # A distinct replacement keeps identical adjacent cells separate.
                    reference = v.substr(R(0, head)) + "\u2064" + v.substr(R(end + 1, v.size()))
                    v.set_reference_document(reference)
                    self.marker_state = state
            if k not in previews:
                # Attach after the invisible language marker so it cannot wrap
                # onto an empty line after a viewport-wide header.
                left = marked if active else plain
                cap = f'<body style="{canvas_style}">{left}{header}{outside}</body>'
                left_edge = f"<body>{left}{stroke}{padding}</body>"
                result.append(sublime.Phantom(R(head + 1), cap, sublime.LAYOUT_INLINE))
                for line in v.lines(R(start, end + 1)):
                    result.append(sublime.Phantom(R(line.a), left_edge, sublime.LAYOUT_INLINE))
                    source_lines.append(line)
                    if not code and not line.empty():
                        markdown_lines.append((line, left_edge))
            outputs = [] if k in self.folded else cell.get("outputs", [])
            sections = []
            for j, out in enumerate(outputs[:40]):
                raw = out.get("data", {}).get("text/html")
                slot = (k, j)
                if raw:
                    tables.add(slot)
                    anchor = self.table_anchors.get(slot, 0)
                    table = table_preview(
                        text(raw),
                        theme["width"],
                        v.em_width(),
                        self.canvas,
                        style["foreground"],
                        anchor,
                    )
                    if table:
                        body, page = table
                        sections.append(
                            '<div class="result">' + page_controls(page, j) + body + "</div>"
                        )
                        continue
                    item = self.preview("render", output=out, theme=dict(theme, anchor=anchor))
                    # Keep the previous page in place while the worker draws its replacement.
                    if item:
                        self.table_images[slot] = item
                    else:
                        item = self.table_images.get(slot)
                else:
                    item = self.preview("render", output=out, theme=theme)
                if not item:
                    continue
                if "image" in item:
                    imgwidth = min(
                        theme["width"], int(item["width"] * (0.5 if "caption" in item else 1))
                    )
                    content = (
                        '<img width="'
                        + str(max(imgwidth, 1))
                        + '" height="'
                        + str(max(1, round(imgwidth * item["height"] / item["width"])))
                        + '" src="data:image/png;base64,'
                        + item["image"]
                        + '">'
                    )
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
            if len(outputs) > 40:
                sections.append(
                    '<div class="result">Showing first 40 outputs. All outputs are saved.</div>'
                )
            # Put the footer and output on the same spacer row. A block
            # phantom would leave a native background gap above and below.
            content = "".join(sections)
            if content:
                content = f'<div style="padding-left:{output_inset - INLINE_MARGIN + fold_inset}px">{content}</div>'
            if k in previews:
                footer = "<div>&nbsp;</div>"
            else:
                badge = execution_badge(
                    cell, self.running == k, k in self.queued, k in self.failed
                ) if code else "&nbsp;"
                footer = (
                    f'<div style="margin:0 {SIDE_MARGIN}px 0 {inset}px;padding:3px {CELL_PADDING}px 0;'
                    f'background-color:{self.source_bg};border-left:1px solid {edge};'
                    f'border-right:1px solid {edge};border-bottom:1px solid {edge}">'
                    f'{badge}<div style="font-size:1px">{inner_width}</div></div>'
                )
                footer = with_stripe(footer, active)
                if not content and end + 2 < v.size():
                    content = '<div style="font-size:0.48rem">&nbsp;</div>'
            panel_phantom(end + 1, footer + content + canvas_width, k)
        for state in (self.table_anchors, self.table_images):
            for slot in state.keys() - tables:
                del state[slot]
        self.cache = {key: self.cache[key] for key in self.visible_keys}
        self.phantoms.update(result)
        v.add_regions(
            "cellar.fold", folded, "region.cellar.canvas",
            flags=sublime.NO_UNDO | sublime.DRAW_NO_OUTLINE | sublime.HIDE_ON_MINIMAP,
        )
        self.empty_carets = self.empty_line_carets()
        state = (
            v.change_count(), self.metrics, self.canvas, self.source_bg, edge,
            fold_inset, tuple(v.folded_regions()), self.empty_carets, self.active_cell, v.is_read_only(),
        )
        if state != getattr(self, "wrap_state", None):
            v.erase_phantoms("cellar.ends")
            v.erase_regions("cellar.right")
            self.pad_markdown_wraps(markdown_lines, output_inset)
            self.draw_right_edges(source_lines, stroke)
            self.wrap_state = state
        # Extend the last output's canvas through unused viewport space.
        # A separate block here would reintroduce a gap at its top edge.
        self.viewport_height = int(v.viewport_extent()[1])
        extra = self.viewport_height - int(v.layout_extent()[1])
        if result and extra > 0:
            last = result[-1]
            fill = f'<div style="font-size:1px;padding-top:{extra}px"></div>'
            body = last.content.rsplit("</body>", 1)[0] + fill + "</body>"
            result[-1] = sublime.Phantom(last.region, body, last.layout, last.on_navigate)
            self.phantoms.update(result)
        if v.settings().get("cellar_command") and getattr(self, "align_pending", False):
            self.align_pending = False
            self.align_cell()

    def empty_line_carets(self):
        v = self.view
        if v.is_read_only():
            return ()
        return tuple(r.b for r in v.sel() if v.line(r.b).empty())

    def draw_right_edges(self, lines, stroke):
        # Measure after placing the left padding and any wrap decorations.
        # Right-aligned annotations tint the scrollbar inset, so use the same
        # inline canvas as headers and outputs wherever it fits.
        v = self.view
        width, height, em = self.metrics
        right = width + self.fold_inset - SIDE_MARGIN - 1
        spare = SIDE_MARGIN - INLINE_MARGIN - 1 - math.ceil(em)
        outside = solid_image(spare, round(height), self.canvas) if spare > 0 else ""
        carets = set(self.empty_carets)
        fallback = []
        for line in lines:
            end = line.end()
            gap = right - round(v.text_to_layout(end)[0])
            # Both inline edges at one point would put an empty line's
            # insertion caret after the right border.
            if gap < 0 or spare < 0 or end in carets:
                fallback.append(R(end))
                continue
            content = f'<body style="padding-left:{gap}px">{stroke}{outside}</body>'
            v.add_phantom("cellar.ends", R(end), content, sublime.LAYOUT_INLINE)
        if fallback:
            margin = solid_image(SIDE_MARGIN - INLINE_MARGIN - 1, round(height), self.canvas)
            annotation = f'<body style="background-color:{self.source_bg}">{stroke}{margin}</body>'
            v.add_regions(
                "cellar.right", fallback, flags=sublime.NO_UNDO | sublime.HIDE_ON_MINIMAP,
                annotations=[annotation] * len(fallback), annotation_color=self.source_bg,
            )

    def pad_markdown_wraps(self, lines, padding):
        v = self.view
        v.erase_phantoms("cellar.wrap")
        width, height, em = self.metrics
        if width <= padding * 2 or height <= 0:
            return
        right = width + self.fold_inset - SIDE_MARGIN - 1
        edge = blend(self.canvas, v.style()["foreground"], 0.18)
        stroke = solid_image(1, round(height), edge)
        # Leave room for the caret and both phantom insets on the previous row.
        tail = SIDE_MARGIN - INLINE_MARGIN - 1 - math.ceil(em)
        outside = solid_image(tail, round(height), self.canvas) if tail > 0 else ""
        for line, spacer in lines:
            point = line.begin()
            y = v.text_to_layout(point)[1] + height
            while y <= v.text_to_layout(line.end())[1]:
                start = v.layout_to_text((0, y + height / 2))
                if not point < start < line.end():
                    break
                # Prefer a word boundary before the right border.
                x, previous_y = v.text_to_layout(start)
                if x > right and previous_y < y:
                    limit = v.layout_to_text((right - em, y - height / 2))
                    if point < limit < start:
                        prefix = v.substr(R(max(point, limit - 32), limit))
                        cut = prefix.rfind(" ")
                        start = limit if cut < 0 else limit - len(prefix) + cut + 1
                        x, previous_y = v.text_to_layout(start)
                point = start
                if previous_y < y and x <= right:
                    gap = round(right - x)
                    body = f'<body style="padding-left:{gap}px">{stroke}{outside}</body>'
                    v.add_phantom("cellar.wrap", R(start), body, sublime.LAYOUT_INLINE)
                v.add_phantom("cellar.wrap", R(start), spacer, sublime.LAYOUT_INLINE)
                y += height

    def copy(self, key, i):
        outputs = self.model.cells[key].get("outputs", [])
        if i < len(outputs):
            self.worker.send("copy", key=key, output=outputs[i])

    def folder(self):
        folders = self.view.window().folders()
        return (
            os.path.dirname(self.path)
            if self.path
            else (folders[0] if folders else str(Path.home()))
        )

    def choose(self, after):
        self.pending = after
        self.worker.send("discover", folder=self.folder())

    def selected(self, choice):
        if self.choice != choice and self.choice and self.state != "Stopped":
            if not sublime.ok_cancel_dialog(
                "Switching kernels will clear live variables. Saved outputs will remain.", "Switch"
            ):
                return
        self.choice = choice
        after = self.pending
        self.pending = None
        if after:
            after()
        else:
            self.submit("start")

    def submit(self, op, cells=None):
        if op == "run":
            self.queued = {item["cell"] for item in cells}
        self.busy += 1
        self.worker.send(op, folder=self.folder(), choice=self.choice, cells=cells or [])
        self.schedule()

    def finish_execution(self):
        # A missing end event means the kernel or helper exited mid-cell.
        if self.running is not None:
            self.failed.add(self.running)
        self.running = None
        self.queued.clear()
        self.schedule()

    def action(self, action, key=None):
        if action == "noop":
            return
        if action == "helper":
            self.finish_execution()
            self.worker.close()
            self.worker = Worker(self)
            self.busy = 0
            self.saving = False
            self.state = "Stopped"
            self.cache.clear()
            self.schedule()
            return
        if action == "interrupt":
            self.worker.send("interrupt")
            return
        if action in ("restart", "stop"):
            if self.choice and sublime.ok_cancel_dialog(
                "This clears the kernel’s live variables.",
                "Restart" if action == "restart" else "Shut Down",
            ):
                self.submit(action)
            return
        if not self.sync():
            sublime.status_message(self.invalid)
            return
        if action in ("save", "save_as"):
            self.save(action == "save_as")
            return
        if action == "kernel":
            if self.busy:
                sublime.status_message("Interrupt execution before changing the kernel.")
                return
            self.choose(None)
            return
        keys = self.model.keys()
        k = key or self.current()
        if k not in keys:
            return
        i = keys.index(k)
        cell = self.model.cells[k]
        if (
            action in ("next", "previous")
            and pref("keyboard") == "jupyter"
            and not self.view.settings().get("cellar_command")
        ):
            self.view.run_command("cellar_mode", dict(nav=True))
        if action in ("next", "previous"):
            self.focus(keys[max(0, min(i + (1 if action == "next" else -1), len(keys) - 1))])
        elif action in ("run", "advance", "run_add", "all"):
            if self.busy and (action == "all" or cell["cell_type"] == "code"):
                sublime.status_message("Cellar is busy. Wait or interrupt the current run.")
                return
            todo = [
                dict(cell=c, source=text(self.model.cells[c]["source"]))
                for c in (keys if action == "all" else [k])
                if self.model.cells[c]["cell_type"] == "code"
            ]
            if todo:
                if not self.choice:
                    self.choose(lambda: self.action(action, k))
                    return
                self.submit("run", todo)
            if pref("keyboard") == "jupyter" and (
                action in ("advance", "run_add")
                or (action == "run" and cell["cell_type"] == "markdown")
            ):
                self.view.run_command("cellar_mode", dict(nav=True))
            if action != "all" and cell["cell_type"] == "markdown" and pref("keyboard") == "jupyter":
                self.preview_markdown(k)
            if action == "run_add" or (action == "advance" and i == len(keys) - 1):
                self.action("add", k)
            elif action == "advance":
                self.action("next", k)
        elif action == "fold":
            self.folded.symmetric_difference_update([k])
            self.schedule()
        elif action == "clear" and cell["cell_type"] == "code":
            self.failed.discard(k)
            cell.update(outputs=[], execution_count=None)
            self.changed()
        elif action in ("above", "add", "markdown", "delete", "up", "down"):
            target = k
            if action == "delete":
                self.structural.add(k)
                keys.remove(k)
                if not keys:
                    keys.append(self.model.add(blank()))
                target = keys[min(i, len(keys) - 1)]
            elif action in ("up", "down"):
                j = i + (1 if action == "down" else -1)
                if j not in range(len(keys)):
                    return
                keys[i], keys[j] = keys[j], keys[i]
            else:
                target = self.model.add(blank("markdown" if action == "markdown" else "code"))
                keys.insert(i if action == "above" else i + 1, target)
            self.replace(keys, target)
            self.changed()

    def save(self, as_new=False):
        if self.saving:
            return
        missing = self.known - set(self.model.keys()) - self.structural
        if missing:
            if not sublime.ok_cancel_dialog(
                "An edit removed %d cell boundary or boundaries. This may merge code or remove outputs. Undo to restore them, or confirm the new structure."
                % len(missing),
                "Save Changes",
            ):
                self.closing = False
                return
        if not self.path or as_new:
            self.closing = False
            sublime.save_dialog(
                self.write,
                [("Jupyter Notebook", ["ipynb"])],
                directory=self.folder(),
                name=os.path.basename(self.path or "Untitled.ipynb"),
                extension="ipynb",
            )
        else:
            self.write(self.path)

    def write(self, path):
        if not path or self.saving or not self.sync():
            return
        if not path.lower().endswith(".ipynb"):
            path += ".ipynb"
        path = os.path.realpath(path)
        if any(doc is not self and doc.path == path for doc in BOOKS.values()):
            sublime.error_message("That notebook is open in another tab.")
            return
        if (
            path != self.path
            and os.path.exists(path)
            and not sublime.ok_cancel_dialog("Replace " + path + "?", "Replace")
        ):
            return
        self.saving = True
        self.worker.send(
            "save",
            path=path,
            book=json.loads(json.dumps(self.model.export())),
            expected=self.digest if path == self.path else sha(path),
            revision=self.revision,
        )

    def receive(self, t):
        ev = t["event"]
        if ev == "choices":
            choices = t["choices"]
            w = self.view.window()

            def pick(i):
                if i == len(choices):
                    sublime.open_dialog(
                        lambda p: (
                            self.selected(dict(label=Path(p).parent.parent.name, exe=p))
                            if p
                            else None
                        )
                    )
                elif i >= 0:
                    self.selected(choices[i])

            w.show_quick_panel(
                [[c["label"], c["exe"]] for c in choices]
                + [["Choose interpreter…", "Select a trusted Python executable"]],
                pick,
            )
        elif ev == "saved":
            self.path, self.digest, self.saved = t["path"], t["sha"], t["revision"]
            if self.revision == self.saved:
                self.known = set(self.model.keys())
                self.structural.clear()
            self.set_notebook_path()
            self.saving = False
            self.backup()
            self.status()
            sublime.status_message("Cellar • Saved " + self.path)
            if self.closing and self.revision == self.saved:
                self.view.close()
            self.closing = False
        elif ev == "copy":
            sublime.set_clipboard(t.get("text", ""))
            sublime.status_message("Cellar • Copied available data")
        elif ev == "render":
            self.cache[t["key"]] = t
            self.schedule()
        elif ev in ("error", "lost"):
            if t.get("op") == "render":
                self.cache[t["key"]] = {"text": "Preview unavailable • " + t["message"]}
                self.schedule()
                return
            if t.get("op") == "save" or ev == "lost":
                self.saving = self.closing = False
            if ev == "lost" or (self.running and not t.get("op")):
                self.finish_execution()
            if ev == "lost":
                self.state = "Disconnected"
                self.busy = 0
            sublime.error_message("Cellar\n" + t["message"])
        elif ev == "finished":
            self.busy = max(0, self.busy - 1)
            self.finish_execution()
        elif ev == "state":
            self.state = t["state"]
            self.schedule()
        elif t.get("cell") in self.model.cells:
            k = t["cell"]
            cell = self.model.cells[k]
            if ev in ("begin", "clear"):
                self.running = k
                self.queued.discard(k)
                self.failed.discard(k)
                self.folded.discard(k)
                for j in range(len(cell.get("outputs", []))):
                    self.table_anchors.pop((k, j), None)
                    self.table_images.pop((k, j), None)
                cell["outputs"] = []
                if ev == "begin":
                    cell["execution_count"] = None
            elif ev == "count":
                cell["execution_count"] = t["count"]
            elif ev == "output":
                out = t["output"]
                outputs = cell["outputs"]
                did = t.get("display")
                if t["update"] and did in self.display:
                    for prev in self.display[did]:
                        prev.update(out)
                elif (
                    out["output_type"] == "stream"
                    and outputs
                    and outputs[-1].get("name") == out["name"]
                ):
                    outputs[-1]["text"] += out["text"]
                else:
                    outputs.append(out)
                    if did:
                        self.display.setdefault(did, []).append(out)
            elif ev == "end":
                if t.get("failed"):
                    self.failed.add(k)
                self.running = None
            self.changed()


def new_notebook():
    return dict(
        nbformat=4,
        nbformat_minor=5,
        metadata={"kernelspec": dict(name="python3", display_name="Python 3", language="python")},
        cells=[blank()],
    )


def open_book(window, path=None, original=None, backup=None):
    if not window or not window.is_valid():
        return
    if path:
        path = os.path.realpath(path)
        for doc in BOOKS.values():
            if doc.path == path:
                doc.view.window().focus_view(doc.view)
                if original and not original.is_dirty():
                    original.close()
                return
    try:
        if backup:
            data = json.loads(backup.read_text(encoding="utf-8"))
            book = data["book"]
            digest = data["digest"]
        elif path and (original is None or Path(path).exists()):
            raw = Path(path).read_bytes()
            source = raw.decode("utf-8-sig")
            # Preserve the original digest even for a zero-byte file.
            book = json.loads(source) if source.strip() else new_notebook()
            digest = hashlib.sha256(raw).hexdigest()
        else:
            book = new_notebook()
            digest = None
        if original and (not original.is_valid() or original.is_dirty()):
            return
        if original:
            for other in BOOKS.values():
                if other.view == original:
                    return
        Model(book)  # Validate before creating a tab.
        v = window.new_file()
        doc = Notebook(v, book, path, digest)
        doc.init()
        if backup:
            doc.recovery = backup
            doc.saved = -1
            if data.get("body"):
                # The last valid snapshot is in book. Keep any unassignable
                # edits available separately, including pre-region drafts.
                raw = window.new_file()
                raw.set_name("Cellar recovery — unassigned edits")
                raw.run_command("append", {"characters": data["body"]})
            doc.changed()
        if original and original.is_valid() and not original.is_dirty():
            original.close()
        window.focus_view(v)
        sublime.set_timeout(
            lambda: doc.focus(doc.model.keys()[0]) if v.is_valid() and not doc.revision else None,
            180,
        )
    except Exception as e:
        sublime.error_message("Could not open notebook. Original file unchanged.\n" + str(e))


class CellarReplaceCommand(sublime_plugin.TextCommand):
    def run(self, edit, body, start=0, stop=None):
        v = self.view
        doc = BOOKS.get(v.id())
        if not doc or not doc.muting:
            return
        # Change the text and all named regions inside one native undo group.
        # Even identical sources can swap places with different outputs.
        v.erase(edit, R(start, v.size() if stop is None else stop))
        # Sublime otherwise expands literal tabs in existing notebook sources.
        settings = v.settings()
        translate = settings.get("translate_tabs_to_spaces")
        try:
            settings.set("translate_tabs_to_spaces", False)
            v.insert(edit, start, body)
        finally:
            settings.set("translate_tabs_to_spaces", translate)
        active = set(doc.model.keys())
        for key in doc.model.cells.keys() - active:
            v.erase_regions("cellar.cell." + key)
        python = []
        for key, head, _, end in doc.model.parts:
            span = R(head, end + 1)
            v.add_regions("cellar.cell." + key, [span], flags=sublime.HIDDEN)
            if doc.model.cells[key]["cell_type"] == "code":
                python.append(span)
        v.add_regions("cellar.python", python, flags=sublime.HIDDEN)


class CellarCommand(sublime_plugin.TextCommand):
    def run(self, edit, action):
        d = BOOKS.get(self.view.id())
        if d:
            d.action(action)

    def is_enabled(self, action):
        return self.view.id() in BOOKS


class CellarHistoryCommand(sublime_plugin.WindowCommand):
    def run(self, redo=False):
        v = self.window.active_view()
        if not v or v.id() not in BOOKS or not v.settings().get("cellar_command"):
            return
        # Undo must run outside a TextCommand edit group. Sublime restores
        # the region changes in the same transaction as the source.
        v.set_read_only(False)
        try:
            v.run_command("redo" if redo else "undo")
        finally:
            v.set_read_only(True)
        BOOKS[v.id()].schedule()


class CellarOpenCommand(sublime_plugin.WindowCommand):
    def run(self, new=False, path=None, recover=False):
        if recover:
            files = sorted(
                (HOME / "recovery").glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True
            )
            files = [f for f in files if all(d.recovery != f for d in BOOKS.values())]
            if not files:
                sublime.status_message("Cellar • No closed drafts to recover")
                return
            labels = [
                json.loads(f.read_text(encoding="utf-8")).get("path") or "Untitled notebook"
                for f in files
            ]
            self.window.show_quick_panel(
                labels,
                lambda i: (
                    ensure(
                        lambda: open_book(
                            self.window,
                            labels[i] if os.path.isabs(labels[i]) else None,
                            backup=files[i],
                        )
                    )
                    if i >= 0
                    else None
                ),
            )
        elif new or path:
            ensure(lambda: open_book(self.window, path))
        else:
            sublime.open_dialog(
                lambda p: ensure(lambda: open_book(self.window, p)) if p else None,
                [("Notebook", ["ipynb"])],
            )


class CellarPresetCommand(sublime_plugin.WindowCommand):
    def run(self, keyboard):
        s = sublime.load_settings(SETTING)
        s.set("keyboard", keyboard)
        sublime.save_settings(SETTING)
        for doc in BOOKS.values():
            if doc.view.settings().get("cellar_command"):
                doc.clear_marker()
                doc.view.set_read_only(False)
                doc.view.erase_status("cellar.mode")
            for key in list(doc.markdown_previews):
                doc.edit_markdown(key)
            doc.view.settings().erase("cellar_command")
            doc.notebook_gutter()
            apply_scheme(doc.view)
            doc.view.erase_status("cellar.mode")
            if keyboard == "jupyter":
                doc.view.run_command("cellar_mode", dict(nav=True))
            elif doc.view.settings().get("vintage_start_in_command_mode"):
                doc.view.run_command("exit_insert_mode")
        sublime.status_message("Cellar • " + keyboard.title() + " keys")


class CellarNoopCommand(sublime_plugin.WindowCommand):
    def run(self):
        pass


class CellarEvents(sublime_plugin.EventListener):
    def on_load(self, v):
        self.auto(v)

    def on_post_save(self, v):
        # A new untitled buffer may have just acquired its .ipynb extension.
        self.auto(v)

    def on_activated(self, v):
        self.auto(v)
        self.hide_vintage_status(v)

    def hide_vintage_status(self, v):
        # Vintage writes its own status after selection and focus events.
        if v.id() in BOOKS and pref("keyboard") == "jupyter":

            def clear():
                if v.is_valid() and v.id() in BOOKS and pref("keyboard") == "jupyter":
                    v.erase_status("mode")

            sublime.set_timeout(clear)

    def auto(self, v):
        path = v.file_name()
        if not path or not path.lower().endswith(".ipynb") or not pref("open_ipynb", True):
            return

        def load():
            if (
                not v.is_valid()
                or v.is_loading()
                or v.is_dirty()
                or not v.window()
                or not v.sheet()
                or v.sheet().is_transient()
            ):
                return
            if v.settings().get("cellar_opened") or v.settings().get("is_widget"):
                return
            v.settings().set("cellar_opened", True)
            ensure(lambda: open_book(v.window(), path, v))

        sublime.set_timeout(load, 125)

    def on_query_context(self, v, key, operator, operand, match_all):
        if key not in ("cellar_vintage", "cellar_jupyter", "cellar_nav"):
            return
        if v.id() not in BOOKS:
            return False
        vintage = pref("keyboard", "jupyter") == "vintage"
        return {
            "cellar_vintage": vintage and bool(v.settings().get("command_mode")),
            "cellar_jupyter": not vintage,
            "cellar_nav": not vintage and bool(v.settings().get("cellar_command")),
        }[key]

    def on_selection_modified(self, v):
        self.hide_vintage_status(v)
        d = BOOKS.get(v.id())
        if d and not d.muting and hasattr(d, "active_cell"):
            # Skip cell padding during single-caret navigation.
            if len(v.sel()) == 1 and v.sel()[0].empty() and not d.invalid:
                pt = v.sel()[0].b
                prev = getattr(d, "last_caret", pt)
                d.last_caret = pt
                # Step across the non-editable spacer rows as one unit.
                parts = d.model.parts
                for idx, (key, head, start, end) in enumerate(parts):
                    following = parts[idx + 1][1] if idx + 1 < len(parts) else v.size() + 1
                    if head <= pt < following:
                        if start <= pt <= end:
                            if key in d.markdown_previews and pt < end and v.is_read_only():
                                d.focus(key, scroll=False)
                                d.schedule()
                            break
                        if pt < start:
                            target = parts[idx - 1][3] if prev >= start and idx else start
                        else:
                            target = (
                                parts[idx + 1][2] if prev <= end and idx + 1 < len(parts) else end
                            )
                        d.last_caret = target
                        v.sel().clear()
                        v.sel().add(R(target))
                        d.schedule()
                        return
            if d.current() != d.active_cell or d.empty_line_carets() != getattr(d, "empty_carets", ()):
                d.schedule()

    def on_post_text_command(self, v, command, args):
        if command in ("unfold", "unfold_all", "fold") and v.id() in BOOKS:
            BOOKS[v.id()].schedule()

    def on_modified(self, v):
        if v.id() in BOOKS:
            BOOKS[v.id()].modified()

    def on_text_command(self, v, command, args):
        doc = BOOKS.get(v.id())
        if doc and command in (
            "revert_hunk",
            "toggle_inline_diff",
            "show_at_center_diff",
            "show_diff_hunk",
        ):
            return ("cellar", {"action": "noop"})
        if (
            doc
            and not doc.invalid
            and not doc.muting
            and command
            in (
                "copy",
                "cut",
                "paste",
                "paste_and_indent",
                "insert",
                "left_delete",
                "right_delete",
            )
        ):
            parts = doc.model.parts
            if any(
                not any(
                    start <= r.begin() and r.end() <= end for _, _, start, end in parts
                )
                for r in v.sel()
            ):
                if command == "copy":
                    chunks = [
                        v.substr(R(max(r.begin(), start), min(r.end(), end)))
                        for r in v.sel()
                        for _, _, start, end in parts
                        if r.begin() <= end and start <= r.end()
                    ]
                    sublime.set_clipboard("\n\n".join(chunks))
                else:
                    sublime.status_message(
                        "Cellar • Edit within a cell or use cell controls."
                    )
                return ("cellar", {"action": "noop"})
        if doc and command in ("left_delete", "right_delete") and not doc.invalid:
            for selection in v.sel():
                if selection.empty() and any(
                    selection.b == (start if command == "left_delete" else end)
                    for _, _, start, end in doc.model.parts
                ):
                    return ("cellar", {"action": "noop"})
        if doc and pref("keyboard") == "jupyter" and command == "exit_insert_mode":
            return ("cellar_mode", dict(nav=True))
        if doc and command in ("save", "save_as", "save_file", "save_all", "prompt_save_as"):
            return (
                "cellar",
                {"action": "save_as" if command in ("save_as", "prompt_save_as") else "save"},
            )

    def on_window_command(self, w, command, args):
        v = w.active_view()
        doc = v and BOOKS.get(v.id())
        if doc and command in (
            "revert_hunk",
            "toggle_inline_diff",
            "show_at_center_diff",
            "show_diff_hunk",
        ):
            return ("cellar_noop", {})
        if command == "save_all":
            for d in list(BOOKS.values()):
                if d.view.window() == w and d.saved != d.revision:
                    d.action("save")
        if not doc:
            return
        if command in ("save", "save_as", "prompt_save_as"):
            sublime.set_timeout(lambda: doc.action("save" if command == "save" else "save_as"))
            return ("cellar_noop", {})
        if command in ("close", "close_file") and doc.revision != doc.saved:
            decision = sublime.yes_no_cancel_dialog(
                "Save changes to this notebook?", "Save", "Discard", "Cellar"
            )
            if decision == sublime.DIALOG_NO:
                doc.saved = doc.revision
                doc.backup()
                return
            if decision == sublime.DIALOG_YES:
                doc.closing = bool(doc.path)
                sublime.set_timeout(lambda: doc.action("save"))
            return ("cellar_noop", {})

    def on_pre_close(self, v):
        doc = BOOKS.get(v.id())
        if doc:
            doc.backup()

    def on_close(self, v):
        doc = BOOKS.pop(v.id(), None)
        if doc:
            doc.worker.close()


class CellarModeCommand(sublime_plugin.TextCommand):
    def run(self, edit, nav):
        v = self.view
        doc = BOOKS.get(v.id())
        if not doc:
            return
        if pref("keyboard") == "jupyter":
            if v.settings().get("command_mode"):
                v.run_command("enter_insert_mode")
                v.run_command("unmark_undo_groups_for_gluing")
            v.settings().set("command_mode", False)
            v.settings().set("inverse_caret_state", False)
            v.erase_status("mode")
        v.settings().set("cellar_command", nav)
        apply_scheme(v)
        if not nav:
            doc.edit_markdown(doc.current())
            doc.clear_marker()
        v.set_read_only(nav)
        if not nav and v.settings().get("command_mode"):
            v.run_command("enter_insert_mode")
        if pref("keyboard") == "jupyter":
            v.set_status("cellar.mode", "Cell navigation" if nav else "Editing cell")
            doc.schedule()
            if nav and not doc.invalid:
                if v.has_non_empty_selection_region():
                    doc.focus(doc.current())
                doc.align_cell()
        else:
            v.erase_status("cellar.mode")


def refresh_layout():
    for d in list(BOOKS.values()):
        v = d.view
        if v.is_valid() and v.window() and v.window().active_view() == v:
            if scheme_key(v) != d.scheme_key or (
                d.scheme_files and v.settings().get("color_scheme") not in d.scheme_files
            ):
                refresh_scheme(d)
                d.schedule()
            # Sublime may also reveal a fold without an explicit unfold command.
            if d.markdown_previews:
                folds = {(r.begin(), r.end()) for r in v.folded_regions()}
                if any(k in d.markdown_previews and (start - 1, end) not in folds
                       for k, _, start, end in d.model.parts):
                    d.schedule()
            if (getattr(d, "metrics", None) != d.layout_metrics()
                    or getattr(d, "viewport_height", None) != int(v.viewport_extent()[1])):
                d.schedule()
    if BOOKS:
        sublime.set_timeout(refresh_layout, 500)


def plugin_unloaded():
    for d in list(BOOKS.values()):
        if d.view.is_valid():
            d.view.erase_phantoms("cellar.ends")
            d.view.erase_phantoms("cellar.wrap")
            d.view.reset_reference_document()
            d.marker_state = None
            d.backup()
        d.worker.close()
