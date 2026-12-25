"""Run manually in Sublime's console with SublBook V2 loaded.

Use exec(open("/absolute/path/to/tools/benchmark.py").read()). This synchronous
test temporarily blocks the editor. It times direct redraw calls, excluding
the host event loop, settling, compositing and physical window resizing.
"""

import sys
from dataclasses import replace
from statistics import median
from time import perf_counter as clock

import sublime


def benchmark(version):
    mod = sys.modules[version + ".editor.document"]
    book = mod.new_notebook()
    book["cells"] = [
        dict(
            cell_type="code",
            source="x = 123\ny = x * 5\nprint(y)",
            metadata={},
            execution_count=None,
            outputs=[],
        )
        for _ in range(200)
    ]
    view = sublime.active_window().new_file()
    doc = mod.Notebook(view, book, None, None)
    try:
        doc.init()
        renderer = doc.renderer
        while getattr(renderer, "pending", {}):
            renderer.drain()
        full = renderer.measure()
        if hasattr(doc, "motion"):
            doc.motion.until = clock() + 5
        times = []
        for delta in range(20, 181, 20):
            renderer.measure = lambda delta=delta: replace(full, width=full.width - delta)
            start = clock()
            doc.draw()
            times.append(round(1000 * (clock() - start), 2))
        print(version, times, "median ms", median(times), "painted", len(renderer.last_painted))
        if hasattr(doc, "motion"):
            doc.motion.until = 0
            doc.draw()
            while renderer.pending:
                renderer.drain()
            window = getattr(renderer, "window", range(200))
            assert set(renderer.cells) == {doc.model.parts[i][0] for i in window}
            assert all(
                layer.geometry[0].width == full.width - 180 for layer in renderer.cells.values()
            )
            assert not renderer.deferred
    finally:
        doc.saved = doc.revision
        view.close()


for package in ("SublBook", "ZSublBookV2"):
    if package + ".editor.document" in sys.modules:
        benchmark(package)
