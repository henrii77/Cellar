"""Cellar • Jupyter notebooks for Sublime Text 4."""

import hashlib
import html
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

import sublime
import sublime_plugin

from .model import HEADER, Model, blank, text

ROOT = Path(__file__).parent
HOME = ROOT.parent.parent / "Cellar"
ENV = HOME / "environment"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
READY = ENV / "cellar-ready-v1"
BOOKS = {}
WAITING = []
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


def short(s):
    return esc(ANSI.sub("", s[:6000])) + ("…" if len(s) > 6000 else "")


CSS = """<style>
body{margin:0;padding:0;color:var(--foreground)}
a{color:var(--bluish);text-decoration:none}
b{color:var(--greenish)}
div.result{padding:0.5rem 0;margin:0 0 0 4px;padding-left:0.5rem}
div.error{border-left:2px solid var(--redish)}
h1{font-size:1.25rem;margin:0.1rem 0} h2{font-size:1.15rem;margin:0.1rem 0} p{margin:0.35rem 0}
pre{margin:0;font-family:monospace}
</style>"""

import base64
import functools
import struct
import zlib


def code_background(view):
    bg = view.style().get("background", "#2c2e34")[:7]
    rgb = [int(bg[i : i + 2], 16) for i in (1, 3, 5)]
    dark = "#" + "".join("%02x" % int(x * 0.77) for x in rgb)
    return dark


def code_scheme(view, dark):
    name = os.path.basename(view.settings().get("color_scheme", ""))
    if not name.endswith(".sublime-color-scheme"):
        return
    scheme = dict(name="Cellar Notebook", variables={}, globals={}, rules=[])
    for path in sublime.find_resources(name):
        layer = sublime.decode_value(sublime.load_resource(path))
        for key in ("variables", "globals"):
            scheme[key].update(layer.get(key, {}))
        scheme["rules"].extend(layer.get("rules", []))
    if not scheme["rules"]:
        return
    bg = view.style()["background"]
    scheme["globals"]["background"] = dark
    scheme["rules"].append(dict(scope="text.cellar", background=bg))
    scheme["rules"].append(dict(scope="text.cellar source.python", background=dark))
    scheme["rules"].append(
        dict(scope="text.cellar meta.cell-header.cellar", foreground=bg, background=bg)
    )
    write_schemes(scheme)
    sublime.set_timeout(lambda: apply_scheme(view), 500)


def write_schemes(scheme):
    for name in ("CellarLocal", "CellarNavigation"):
        if name == "CellarNavigation":
            scheme["globals"].update(
                caret="#00000000", block_caret="#00000000", block_caret_border="#00000000"
            )
        dest = ROOT / (name + ".sublime-color-scheme")
        data = json.dumps(scheme)
        if not dest.exists() or dest.read_text() != data:
            dest.write_text(data)


def apply_scheme(view):
    if not view.is_valid():
        return
    name = "CellarNavigation" if view.settings().get("cellar_command") else "CellarLocal"
    if (ROOT / (name + ".sublime-color-scheme")).exists():
        view.settings().set("color_scheme", "Packages/Cellar/" + name + ".sublime-color-scheme")


@functools.lru_cache(maxsize=512)
def solid_image(width, height, fill):
    def chunk(tag, b):
        return struct.pack(">I", len(b)) + tag + b + struct.pack(">I", zlib.crc32(tag + b))

    row = bytes(1) + bytes.fromhex(fill[1:7]) * width
    data = (
        bytes.fromhex("89504e470d0a1a0a")
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * height))
        + chunk(b"IEND", b"")
    )
    return '<img width="%s" height="%s" src="data:image/png;base64,%s">' % (
        width,
        height,
        base64.b64encode(data).decode(),
    )


class Notebook:
    def __init__(self, view, book, path, digest):
        self.view = view
        self.model = Model(book)
        self.path = path
        self.digest = digest
        self.worker = Worker(self)
        self.phantoms = sublime.PhantomSet(view, "cellar")
        self.cache = {}
        self.display = {}
        self.choice = None
        self.state = "Stopped"
        self.busy = 0
        self.running = None
        self.pending = None
        self.revision = 0
        self.saved = 0 if path else -1
        self.saving = False
        self.closing = False
        self.invalid = ""
        self.structural = set()
        self.layouts = set()
        self.known = set(self.model.keys())
        self.redraw = False
        self.recovery = HOME / "recovery" / (uuid.uuid4().hex + ".json")
        self.folded = set()
        self.muting = False

    def notebook_gutter(self):
        self.view.settings().set("line_numbers", False)
        self.view.settings().set("gutter", False)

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
        v.settings().set("word_wrap", False)
        self.set_notebook_path()
        v.assign_syntax("Packages/Cellar/Cellar.sublime-syntax")
        self.canvas = v.style()["background"]
        self.dark = code_background(v)
        try:
            code_scheme(v, self.dark)
        except Exception as e:
            print("Cellar theme:", e)
        v.settings().set("highlight_line", False)
        v.settings().set("line_padding_top", 0)
        v.settings().set("line_padding_bottom", 0)
        if pref("keyboard") == "jupyter":
            v.run_command("cellar_mode", dict(nav=True))
        self.replace(self.model.keys(), self.model.keys()[0])
        v.clear_undo_stack()
        self.render_markdown()
        self.draw()

    def replace(self, keys, target):
        self.layouts.add(tuple(keys))
        previews = [k for k in keys if self.markdown_fold(k) is not None]
        v = self.view
        viewport = v.viewport_position()
        old = self.model.parts if v.size() else []
        body = self.model.compose(keys)
        self.model.read(body)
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
            for preview in previews:
                if self.markdown_fold(preview) is None:
                    self.render_markdown(preview)
        finally:
            self.muting = False
            v.set_read_only(readonly)

        # Refresh decorations before measuring the new cell or scrolling.
        self.align_pending = False
        self.draw()
        v.set_viewport_position(viewport, False)
        self.align_cell()

    def focus(self, k, scroll=True):
        pos = next(start for key, _, start, _ in self.model.parts if key == k)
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
        bottom = v.text_to_layout(end)[1] + v.line_height() + 12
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
            if tuple(m.group(2) for m in HEADER.finditer(body)) not in self.layouts:
                raise ValueError("Cell header changed. Undo the edit and use the cell controls.")
            self.model.read(body)
            self.invalid = ""
            return True
        except ValueError as e:
            self.invalid = str(e)
            return False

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
            or "Cellar • " + (self.choice or {}).get("label", "Select Python") + " • " + self.state,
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

    def draw(self):
        self.redraw = False
        v = self.view
        if not v.is_valid() or BOOKS.get(v.id()) != self:
            return
        self.status()
        if self.invalid:
            self.phantoms.update([])
            return
        result = []
        self.visible_keys = set()
        style = v.style()
        theme = dict(foreground=style["foreground"], background=self.canvas)
        # Sublime reserves a quarter rem on each side of an inline phantom.
        # Offset the outer half only, keeping the inner gap before the text.
        margin = -int(v.settings().get("font_size", 18) / 4) - 1
        if v.settings().get("margin") != margin:
            v.settings().set("margin", margin)
        self.metrics = (int(v.viewport_extent()[0]), v.line_height(), v.em_width())
        self.active_cell = self.current()
        theme["width"] = max(240, int(v.viewport_extent()[0] or 960) - 32)

        def marker(pt, key, background):
            # Keep the same gutter width when selection moves between cells.
            fill = "#309bd6" if self.active_cell == key else background
            img = solid_image(4, int(v.line_height()), fill)
            result.append(
                sublime.Phantom(
                    R(pt),
                    '<body style="padding:0;margin:0">' + img + "</body>",
                    sublime.LAYOUT_INLINE,
                )
            )

        def block(pt, content, key, divider=None):
            def click(href):
                if href.startswith("copy-"):
                    self.copy(key, int(href[5:]))

            # Use the same rule above and below code, independent of output count.
            tone = self.canvas
            if divider:
                tone = "#" + "".join(
                    "%02x"
                    % round(
                        int(self.canvas[i : i + 2], 16) * 0.86
                        + int(style["foreground"][i : i + 2], 16) * 0.14
                    )
                    for i in (1, 3, 5)
                )
            # The hidden header already supplies one row above the top rule.
            # Mirror it below the bottom rule, including when the font changes.
            rule = solid_image(max(2, self.metrics[0] - 1), 2 if divider else 1, tone)
            gap = f"0 0 {round(v.line_height())}px 0" if divider == "bottom" else "0"
            panel = (
                '<div style="background-color:'
                + self.canvas
                + '">'
                + f'<div style="font-size:1px;margin:0;padding:{gap}">'
                + rule
                + "</div>"
                + content
                + "</div>"
            )
            result.append(
                sublime.Phantom(
                    R(pt), "<body>" + CSS + panel + "</body>", sublime.LAYOUT_BLOCK, click
                )
            )

        folds = set((r.a, r.b) for r in v.folded_regions())
        for k, head, start, end in self.model.parts:
            cell = self.model.cells[k]
            code = cell["cell_type"] == "code"
            if code:
                block(head, "", k, divider="top")
                # Native Python background spans the viewport, including spacer rows.
                for line in v.split_by_newlines(R(start - 2, end + 2)):
                    marker(line.begin(), k, self.dark)
            elif cell["cell_type"] == "markdown" and (start, end) in folds:
                item = self.preview("markdown", source=text(cell["source"]))
                markup = item.get("markup") or esc(item.get("text", "Rendering…"))
                border = "#309bd6" if self.active_cell == k else theme["background"]
                block(
                    head,
                    '<div style="margin:0 0 0 0.25rem;padding:0.2rem 0.25rem;border-left:4px solid '
                    + border
                    + '">'
                    + markup
                    + "</div>",
                    k,
                )
            else:
                for line in v.split_by_newlines(R(start, end)):
                    marker(line.begin(), k, self.canvas)
            outputs = [] if k in self.folded else cell.get("outputs", [])
            sections = []
            for j, out in enumerate(outputs[:40]):
                item = self.preview("render", output=out, theme=theme)
                if not item:
                    continue
                if "image" in item:
                    imgwidth = min(
                        theme["width"], int(item["width"] * (0.65 if "caption" in item else 1))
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
                        content += "<br>" + esc(item["caption"])
                else:
                    content = "<pre>" + short(item.get("text", "")) + "</pre>"
                    if len(item.get("text", "")) > 6000:
                        content += "<br>" + link("copy-" + str(j), "Copy full output")
                sections.append(
                    '<div class="result'
                    + (" error" if item.get("error") else "")
                    + '">'
                    + content
                    + "</div>"
                )
            if len(outputs) > 40:
                sections.append(
                    '<div class="result">Showing first 40 outputs. All outputs are saved.</div>'
                )
            if code or sections:
                block(
                    end + 1 if code else end,
                    "".join(sections),
                    k,
                    divider="bottom" if code else None,
                )
        self.cache = {key: self.cache[key] for key in self.visible_keys}
        self.phantoms.update(result)
        if v.settings().get("cellar_command") and getattr(self, "align_pending", False):
            self.align_pending = False
            self.align_cell()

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
        self.busy += 1
        self.worker.send(op, folder=self.folder(), choice=self.choice, cells=cells or [])
        self.schedule()

    def render_markdown(self, key=None):
        v = self.view
        for k, _, start, end in self.model.parts:
            cell = self.model.cells[k]
            if (
                key not in (None, k)
                or cell["cell_type"] != "markdown"
                or not text(cell["source"]).strip()
            ):
                continue
            if any(start < r.b < end for r in v.sel()):
                self.focus(k)
            v.fold(R(start, end))
        self.schedule()

    def markdown_fold(self, key):
        for k, _, start, end in self.model.parts:
            if (
                k == key
                and self.model.cells[k]["cell_type"] == "markdown"
                and R(start, end) in self.view.folded_regions()
            ):
                return R(start, end)

    def action(self, action, key=None):
        if action == "helper":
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
        if action == "edit_markdown":
            if cell["cell_type"] == "markdown":
                region = self.markdown_fold(k)
                if region is not None:
                    self.view.unfold(region)
                self.focus(k)
                self.view.run_command("cellar_mode", {"nav": False})
                self.draw()
            return
        if (
            action in ("next", "previous")
            and pref("keyboard") == "jupyter"
            and not self.view.settings().get("cellar_command")
        ):
            self.view.run_command("cellar_mode", dict(nav=True))
        if action in ("next", "previous"):
            self.focus(keys[max(0, min(i + (1 if action == "next" else -1), len(keys) - 1))])
        elif action in ("run", "advance", "run_add", "all"):
            if self.busy:
                sublime.status_message("Cellar is busy. Wait or interrupt the current run.")
                return
            if action == "all" or cell["cell_type"] == "markdown":
                self.render_markdown(None if action == "all" else k)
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
            if action == "run_add" or (action == "advance" and i == len(keys) - 1):
                self.action("add", k)
            elif action == "advance":
                self.action("next", k)
        elif action == "fold":
            self.folded.symmetric_difference_update([k])
            self.schedule()
        elif action == "clear" and cell["cell_type"] == "code":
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
            if t.get("op") in ("render", "markdown"):
                self.cache[t["key"]] = {"text": "Preview unavailable • " + t["message"]}
                self.schedule()
                return
            if t.get("op") == "save" or ev == "lost":
                self.saving = self.closing = False
            if ev == "lost":
                self.state = "Disconnected"
                self.busy = 0
            sublime.error_message("Cellar\n" + t["message"])
        elif ev == "finished":
            self.busy = max(0, self.busy - 1)
            self.running = None
            self.schedule()
        elif ev == "state":
            self.state = t["state"]
            self.schedule()
        elif t.get("cell") in self.model.cells:
            k = t["cell"]
            cell = self.model.cells[k]
            if ev in ("begin", "clear"):
                self.running = k
                self.folded.discard(k)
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
                mapping = dict(zip(data["keys"], doc.model.keys()))
                body = HEADER.sub(
                    lambda m: m.group(0).rsplit(" ", 1)[0] + " " + mapping.get(m[2], m[2]),
                    data["body"],
                )
                v.run_command("cellar_replace", dict(body=body))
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
        if self.view.id() in BOOKS:
            self.view.replace(edit, R(start, self.view.size() if stop is None else stop), body)


class CellarCommand(sublime_plugin.TextCommand):
    def run(self, edit, action):
        d = BOOKS.get(self.view.id())
        if d:
            d.action(action)

    def is_enabled(self, action):
        return self.view.id() in BOOKS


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
                doc.view.set_read_only(False)
                doc.view.erase_status("cellar.mode")
            doc.view.settings().erase("cellar_command")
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
        if key == "cellar_preview":
            doc = BOOKS.get(v.id())
            return bool(doc and doc.markdown_fold(doc.current()) is not None)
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
            # Treat the hidden header row as spacing during single-caret navigation.
            if len(v.sel()) == 1 and v.sel()[0].empty() and not d.invalid:
                pt = v.sel()[0].b
                prev = getattr(d, "last_caret", pt)
                d.last_caret = pt
                # Step across the non-editable header and spacer rows as one unit.
                parts = d.model.parts
                for idx, (_, head, start, end) in enumerate(parts):
                    following = parts[idx + 1][1] if idx + 1 < len(parts) else v.size() + 1
                    if head <= pt < following:
                        if start <= pt <= end:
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
            if d.current() != d.active_cell:
                d.schedule()

    def on_post_text_command(self, v, command, args):
        if command in ("unfold", "unfold_all", "fold") and v.id() in BOOKS:
            BOOKS[v.id()].schedule()

    def on_modified(self, v):
        if v.id() in BOOKS:
            BOOKS[v.id()].modified()

    def on_text_command(self, v, command, args):
        doc = BOOKS.get(v.id())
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
            if getattr(d, "metrics", None) != (
                int(v.viewport_extent()[0]),
                v.line_height(),
                v.em_width(),
            ):
                d.schedule()
    if BOOKS:
        sublime.set_timeout(refresh_layout, 500)


def plugin_unloaded():
    for d in list(BOOKS.values()):
        if d.view.is_valid():
            d.backup()
        d.worker.close()
