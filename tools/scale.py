"""Run from the Sublime console with the comparison package installed.

exec(open("/absolute/path/to/tools/scale.py").read())
Uses scratch tabs. Direct command timings exclude presentation and deferred work.
"""

import sys
from statistics import median
from time import perf_counter

import sublime


def measure(doc, count):
    view = doc.view
    start = perf_counter()
    doc.init()
    opened = perf_counter() - start

    view.run_command("subl_book_next_mode", {"nav": False})
    key = doc.model.parts[count // 2][0]
    doc.focus(key, scroll=False)
    point = doc.model.parts[count // 2][2]
    view.set_viewport_position((0, view.text_to_layout(point)[1]), False)
    doc.draw()
    assert key in doc.renderer.cells
    samples = []
    for i in range(21):
        start = perf_counter()
        view.run_command("insert", {"characters": "x"})
        edited = perf_counter()
        doc.draw()
        drawn = perf_counter()
        assert not doc.invalid and doc.model.cells[key]["source"] == "x" * (i + 1) + "z = 0"
        samples.append(((edited - start) * 1000, (drawn - edited) * 1000))
    view.run_command("insert", {"characters": "π🌍"})
    assert doc.model.cells[key]["source"].startswith("x" * 21 + "π🌍")
    view.run_command("undo")
    assert doc.model.cells[key]["source"] == view.substr(
        sublime.Region(*doc.model.parts[count // 2][2:])
    )
    view.run_command("redo")
    before = list(doc.model.parts)
    assert doc.sync() and before == list(doc.model.parts)
    if count == 100:
        doc.action("add", key)
        assert len(doc.model.parts) == count + 1
        view.run_command("undo")
        assert len(doc.model.parts) == count and not doc.invalid
        view.run_command("redo")
        assert len(doc.model.parts) == count + 1 and not doc.invalid
    timings = [(round(median(s), 3), round(sorted(s)[-2], 3)) for s in zip(*samples)]
    print(
        count,
        "init ms",
        round(opened * 1000, 2),
        "edit/draw (median,p95) ms",
        timings,
        "mounted",
        len(doc.renderer.cells),
    )


def run_scale():
    mod = sys.modules["ZSublBookV2.editor.document"]
    for count in (10, 100, 1000, 10000):
        book = mod.new_notebook()
        book["cells"] = [
            dict(
                cell_type="code",
                source="z = 0",
                metadata={},
                execution_count=None,
                outputs=[],
            )
            for _ in range(count)
        ]
        view = sublime.active_window().new_file()
        doc = mod.Notebook(view, book, None, None)
        try:
            measure(doc, count)
        finally:
            doc.saved = doc.revision
            view.close()


run_scale()
