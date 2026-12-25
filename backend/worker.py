"""One isolated worker per notebook. Only explicit run/start requests launch code."""

import base64
import csv
import hashlib
import io
import json
import os
import queue
import shutil
import stat
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import nbformat
from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager

# Python -I omits the package root, which we need for shared table rendering.
# This runs in a separate worker process, so Sublime's import path is unchanged.
sys.path.append(str(Path(__file__).resolve().parents[1]))
from rendering.table_layout import column_page, table_preview

lock = threading.Lock()


def emit(event, **fields):
    with lock:
        print(json.dumps(dict(event=event, **fields), ensure_ascii=True), flush=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def save(path, book, expected):
    path = Path(path).resolve()
    if book.get("nbformat") != 4:
        raise ValueError("Only nbformat 4 notebooks can be saved.")
    nbformat.validate(nbformat.from_dict(book))
    payload = (json.dumps(book, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode()
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".sublbook-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if digest(path) != expected:
            raise ValueError(
                "This file changed on disk. Use Save As to keep your edits separately."
            )
        if path.exists():
            os.chmod(name, stat.S_IMODE(path.stat().st_mode))
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
    return hashlib.sha256(payload).hexdigest()


def discover(folder):
    choices, seen = [], set()

    def add(label, exe, name=None):
        if not exe:
            return
        exe = os.path.abspath(os.path.expanduser(str(exe)))
        if exe in seen or not os.path.isfile(exe) or not os.access(exe, os.X_OK):
            return
        seen.add(exe)
        choices.append(dict(label=label, exe=exe, name=name))

    def env(root):
        p = Path(root)
        for sub in ("bin/python", "Scripts/python.exe", "python.exe"):
            add(p.name, p / sub)

    current = Path(folder)
    for parent in (current, *current.parents):
        for sub in (".venv", "venv", "env"):
            env(parent / sub)
    add("SublBook • bundled Python", sys.executable)
    for key in ("CONDA_PREFIX", "VIRTUAL_ENV"):
        if os.getenv(key):
            env(os.environ[key])
    home = Path.home()
    registry = home / ".conda/environments.txt"
    if registry.exists():
        for line in registry.read_text(errors="replace").splitlines():
            if line.strip():
                env(line.strip())
    for sub in (
        ".virtualenvs",
        ".venvs",
        ".conda/envs",
        "miniconda3/envs",
        "anaconda3/envs",
        "miniforge3/envs",
        ".local/share/uv/python",
        ".local/share/virtualenvs",
    ):
        for path in sorted((home / sub).glob("*")):
            env(path)
    for sub in ("miniconda3", "anaconda3", "miniforge3"):
        env(home / sub)
    for name, record in KernelSpecManager().get_all_specs().items():
        spec = record["spec"]
        if spec.get("language", "").lower() != "python" or not spec.get("argv"):
            continue
        exe = spec["argv"][0]
        if os.path.isabs(exe):
            add(spec.get("display_name", name), exe, name)
        elif shutil.which(exe):
            add(spec.get("display_name", name), shutil.which(exe), name)
    for loc in (
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/usr/bin/python3",
        shutil.which("python3"),
        shutil.which("python"),
    ):
        add("Python", loc)
    return choices


def joined(s):
    return "".join(s) if isinstance(s, list) else s


def grid(raw):
    from bs4 import BeautifulSoup

    if len(raw) > 4_000_000 or "<table" not in raw.lower():
        return []
    table = BeautifulSoup(raw, "html.parser").find("table")
    if not table:
        return []
    return [
        [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"], recursive=False)]
        for tr in table.find_all("tr", limit=1001)
    ]


def picture(data):
    from PIL import Image

    raw = base64.b64decode(data)
    im = Image.open(io.BytesIO(raw))
    if im.width * im.height > 24000000:
        raise ValueError("Image too large")
    im.thumbnail((1500, 960))
    return png(im.convert("RGBA"))


def png(image):
    fp = io.BytesIO()
    image.save(fp, format="PNG")
    return dict(
        image=base64.b64encode(fp.getvalue()).decode(), width=image.width, height=image.height
    )


def equation_png(formula, size, color):
    """Use MathText directly, without pyplot, external TeX or the notebook kernel."""
    if not formula or len(formula) > 2048:
        return {}
    from matplotlib.font_manager import FontProperties
    from matplotlib.mathtext import MathTextParser
    from PIL import Image
    import numpy as np

    expression = "$" + formula + "$"
    font = FontProperties(size=max(6, min(size, 96)))
    # Check dimensions before allocating a 2x raster for the transparent preview.
    metrics = MathTextParser("path").parse(expression, dpi=144, prop=font)
    if not (0 < metrics.width <= 12000 and 0 < metrics.height <= 2000
            and metrics.width * metrics.height <= 4000000):
        return {}
    parsed = MathTextParser("agg").parse(expression, dpi=144, prop=font)
    alpha = Image.fromarray(np.asarray(parsed.image))
    image = Image.new("RGBA", alpha.size, color)
    image.putalpha(alpha)
    return png(image)


def table_png(rows, theme):
    from PIL import Image, ImageColor, ImageDraw, ImageFont

    def rgb(key, fallback):
        try:
            return ImageColor.getrgb(theme[key][:7])
        except Exception:
            return ImageColor.getrgb(fallback)

    bg, fg = rgb("background", "#252932"), rgb("foreground", "#d3d8df")
    blend = lambda a: tuple(int(x + (y - x) * a) for x, y in zip(bg, fg))

    def font(bold):
        for name in (
            (
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
                if bold
                else "/System/Library/Fonts/Supplemental/Arial.ttf"
            ),
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        ):
            try:
                return ImageFont.truetype(name, 27)
            except OSError:
                pass
        return ImageFont.load_default(size=26)

    regular, strong = font(False), font(True)
    # Draw at 2x for Retina. Keep compact numeric columns and wrap prose.
    n = max(map(len, rows))
    shown = rows if len(rows) <= 15 else rows[:11] + [["…"] * n] + rows[-3:]
    budget = max(540, min(5400, 2 * int(theme.get("width", 1250))))
    # Bound expensive font measurements to the current page.
    minimum = [
        min(
            220,
            36 + 18 * max(2, max((len(r[j]) for r in shown if j < len(r)), default=0)),
        )
        for j in range(n)
    ]
    indices, page = column_page(
        minimum, budget, 0, theme.get("anchor", 0), bool(rows[0]) and rows[0][0] == ""
    )
    widths = []
    clipped = len(rows) > 15
    for col in indices:
        width = max(
            [
                int((strong if i == 0 else regular).getlength(r[col][:60])) + 36
                for i, r in enumerate(shown)
                if len(r) > col
            ]
            + [60]
        )
        widths.append(min(width, 460))
    while sum(widths) > budget:
        i = max(range(len(widths)), key=lambda j: widths[j] - minimum[indices[j]])
        widths[i] -= min(8, widths[i] - minimum[indices[i]])
    w = sum(widths)
    heights = []
    layout = []
    for i, row in enumerate(shown):
        face = strong if i == 0 else regular
        lines = []
        for j, width in zip(indices, widths):
            value = row[j] if j < len(row) else ""
            rest = value[:160]
            part = []
            for _ in range(2):
                length = len(rest)
                while length and face.getlength(rest[:length]) > width - 32:
                    length -= 1
                if length < len(rest) and " " in rest[:length]:
                    length = rest.rfind(" ", 0, length) or length
                part.append(rest[:length])
                rest = rest[length:].lstrip()
                if not rest:
                    break
            if rest or len(value) > 160:
                clipped = True
                while part[-1] and face.getlength(part[-1] + "…") > width - 32:
                    part[-1] = part[-1][:-1]
                part[-1] += "…"
            lines.append(part)
        heights.append(16 + 34 * max(map(len, lines)))
        layout.append(lines)
    image = Image.new("RGB", (w, sum(heights)), bg)
    d = ImageDraw.Draw(image)
    y = 0
    for i, (row, h) in enumerate(zip(layout, heights)):
        d.rectangle(
            (0, y, w, y + h - 1), fill=blend(0.115 if i == 0 else 0.055 if i % 2 == 0 else 0)
        )
        face = strong if i == 0 else regular
        x = 0
        for lines, width in zip(row, widths):
            for a, line in enumerate(lines):
                d.text(
                    (x + width - 16, y + h // 2 + 34 * a - 17 * (len(lines) - 1)),
                    line,
                    font=face,
                    fill=fg,
                    anchor="rm",
                )
            x += width
        y += h
    # At 2x resolution two pixels match the native table's one-pixel rule.
    x = 0
    for width in widths[:-1]:
        x += width
        d.rectangle((x - 1, 0, x, image.height - 1), fill=blend(0.24))
    result = png(image)
    result["page"] = page
    result["caption"] = "Preview truncated" if clipped or any("..." in r for r in rows) else ""
    return result


def render(out, theme, copy=False):
    if out.get("output_type") == "stream":
        return {"text": joined(out["text"]), "error": out.get("name") == "stderr"}
    if out.get("output_type") == "error":
        return {
            "error": True,
            "text": "\n".join(out.get("traceback", [])) or out.get("evalue", "Error"),
        }
    data = out.get("data", {})
    if "text/html" in data:
        raw = joined(data["text/html"])
        if not copy and "em" in theme:
            preview = table_preview(
                raw,
                theme["width"],
                theme["em"],
                theme["background"],
                theme["foreground"],
                theme.get("anchor", 0),
            )
            if preview:
                body, page = preview
                return {"table": body, "page": page}
        rows = grid(raw)
        if rows and any(rows):
            if copy:
                buf = io.StringIO()
                csv.writer(buf, delimiter="\t").writerows(rows)
                return {"text": buf.getvalue()}
            return table_png(rows, theme)
    for mime in ("image/png", "image/jpeg"):
        if mime in data:
            return picture(joined(data[mime]))
    return {
        "text": joined(
            data.get("text/plain", data.get("text/markdown", "Saved output • " + ", ".join(data)))
        )
    }


class Session:
    def __init__(self):
        self.manager = self.client = None
        self.choice = None
        self.tasks = queue.Queue()
        self.cancel = threading.Event()
        self.closed = False

    def stop(self):
        if self.client:
            self.client.stop_channels()
            self.client = None
        if self.manager:
            try:
                self.manager.shutdown_kernel(now=True)
            finally:
                self.manager = None
        emit("state", state="Stopped")

    def start(self, choice, folder):
        if self.manager and self.manager.is_alive() and self.choice == choice:
            return
        self.stop()
        self.choice = choice
        emit("state", state="Starting")
        exe = choice["exe"]
        if not os.path.isfile(exe):
            raise RuntimeError("Interpreter no longer exists. Select another kernel.")
        import subprocess

        result = subprocess.run(
            [exe, "-I", "-c", "import ipykernel"], capture_output=True, timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        if result.returncode:
            raise RuntimeError(
                "Install ipykernel in " + exe + " or select SublBook’s bundled Python."
            )
        km = self.manager = KernelManager(kernel_name=choice.get("name") or "python3")
        if os.name != "nt":
            km.transport = "ipc"
            km.ip = os.path.join(tempfile.gettempdir(), "sublbook-" + os.urandom(6).hex())
        if not choice.get("name"):
            km.kernel_spec.argv = [exe, "-m", "ipykernel_launcher", "-f", "{connection_file}"]
        env = os.environ.copy()
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        env["MPLBACKEND"] = "module://matplotlib_inline.backend_inline"
        env["PATH"] = str(Path(exe).parent) + os.pathsep + env.get("PATH", "")
        km.start_kernel(cwd=folder, env=env)
        self.client = km.blocking_client()
        self.client.start_channels()
        self.client.wait_for_ready(timeout=30)
        emit("state", state="Idle")

    def execute(self, task):
        kc = self.client
        cell = task["cell"]
        emit("state", state="Busy")
        mid = kc.execute(task["source"], allow_stdin=False, stop_on_error=True)
        emit("begin", cell=cell)
        pending = False
        failed = False
        while not self.closed:
            try:
                msg = kc.get_iopub_msg(timeout=0.25)
            except queue.Empty:
                if not self.manager.is_alive():
                    raise RuntimeError("Kernel exited. Restart it before running more cells.")
                if self.cancel.is_set() and time.monotonic() - self.cancelled_at > 5:
                    raise RuntimeError("Kernel did not interrupt. Restart it.")
                continue
            if msg["parent_header"].get("msg_id") != mid:
                continue
            typ = msg["msg_type"]
            c = msg["content"]
            if typ == "status" and c["execution_state"] == "idle":
                break
            if typ == "execute_input":
                emit("count", cell=cell, count=c["execution_count"])
            if typ == "clear_output":
                pending = c.get("wait", False)
                if not pending:
                    emit("clear", cell=cell)
            if typ in ("execute_result", "display_data", "stream", "error", "update_display_data"):
                if pending:
                    emit("clear", cell=cell)
                    pending = False
                if typ == "error":
                    failed = True
                fields = {
                    "stream": ["name", "text"],
                    "error": ["ename", "evalue", "traceback"],
                    "execute_result": ["execution_count", "data", "metadata"],
                }.get(typ, ["data", "metadata"])
                out = {k: c[k] for k in fields}
                out["output_type"] = "display_data" if typ == "update_display_data" else typ
                emit(
                    "output",
                    cell=cell,
                    output=out,
                    display=c.get("transient", {}).get("display_id"),
                    update=typ == "update_display_data",
                )
        if not self.closed:
            try:
                kc.get_shell_msg(timeout=2)
            except queue.Empty:
                pass
        emit("end", cell=cell, failed=failed)
        emit("state", state="Idle")
        return not failed

    def run(self):
        try:
            while True:
                task = self.tasks.get()
                if task is None or self.closed:
                    break
                try:
                    op = task["op"]
                    self.cancel.clear()
                    if op in ("restart", "stop"):
                        self.stop()
                    if op != "stop":
                        self.start(task["choice"], task["folder"])
                        for cell in task.get("cells", []):
                            if self.cancel.is_set() or not self.execute(cell):
                                break
                except Exception as e:
                    self.stop()
                    emit("error", message=str(e))
                finally:
                    emit("finished")
        finally:
            self.stop()

    def handle(self, t):
        op = t["op"]
        if op == "discover":
            emit("choices", choices=discover(t["folder"]))
        elif op == "save":
            sha = save(t["path"], t["book"], t.get("expected"))
            emit("saved", sha=sha, path=t["path"], revision=t["revision"])
        elif op == "render" and "equation" in t:
            image = equation_png(t["equation"], t["size"], t["color"])
            emit("render", key=t["key"], **image)
        elif op in ("render", "copy"):
            result = render(t["output"], t.get("theme", {}), op == "copy")
            emit(op, key=t["key"], **result)
        else:
            if op in ("interrupt", "restart", "stop", "close"):
                self.cancelled_at = time.monotonic()
                self.cancel.set()
                if self.manager and self.manager.has_kernel:
                    self.manager.interrupt_kernel()
            if op not in ("interrupt", "close"):
                self.tasks.put(t)


def dispatch(session, task):
    try:
        session.handle(task)
    except Exception as e:
        emit("error", message=str(e), op=task.get("op"), key=task.get("key"))


if __name__ == "__main__":
    previews = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview")
    session = Session()
    thread = threading.Thread(target=session.run)
    thread.start()
    try:
        for line in sys.stdin:
            task = {}
            try:
                task = json.loads(line)
                if task["op"] == "close":
                    break
                if task["op"] in ("render", "copy"):
                    previews.submit(dispatch, session, task)
                else:
                    dispatch(session, task)
            except Exception as e:
                emit("error", message=str(e), op=task.get("op"), key=task.get("key"))
    finally:
        previews.shutdown(wait=False, cancel_futures=True)
        session.closed = True
        session.cancel.set()
        session.tasks.put(None)
        thread.join()
