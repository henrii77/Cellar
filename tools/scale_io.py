"""Run with SublBook's Python from the repository root. Uses a temporary directory."""

import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.worker import save
from core.notebook import Model, blank
from core.recovery import Draft


def timed(label, fn):
    start = perf_counter()
    result = fn()
    print(label, round((perf_counter() - start) * 1000, 2), "ms", flush=True)
    return result


def run(folder, distributed):
    print("10,000 cells, 100 MB", "distributed" if distributed else "in one cell")
    cells = [dict(blank(), source="x = 1", id=f"c{i}") for i in range(10000)]
    for i, cell in enumerate(cells):
        target = cell if distributed else cells[0]
        target["outputs"].append(
            dict(output_type="stream", name="stdout", text=str(i).zfill(10000))
        )
    model = Model(dict(nbformat=4, nbformat_minor=5, metadata={}, cells=cells))
    snapshot = timed("snapshot", model.snapshot)
    path = folder / "bench.ipynb"
    timed("save", lambda: save(path, snapshot, None))
    reopened = timed("reopen", lambda: Model(json.loads(path.read_bytes())))
    assert reopened.export() == snapshot
    del reopened
    draft = Draft()
    timed(
        "backup",
        lambda: draft.write(draft.reserve(), folder / "draft.json", dict(book=snapshot)),
    )
    assert json.loads((folder / "draft.json").read_bytes())["book"] == snapshot


if __name__ == "__main__":
    for spread in (True, False):
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), spread)
