import json
import random
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.notebook import Model, blank
from core.recovery import Draft
from kernel.session import Session
from rendering.outputs import Outputs, stream_preview
from rendering.plan import PlanIndex


class Editing(unittest.TestCase):
    def test_edits_match_full_projection_across_blocks(self):
        model = Model(dict(nbformat=4, cells=[dict(blank(), source=["abc"]) for _ in range(513)]))
        rng = random.Random(17)
        for i in [0, 127, 128, 255, 512] + [rng.randrange(513) for _ in range(80)]:
            key, head, start, end = model.parts[i]
            a = rng.randint(start, end)
            b = rng.randint(a, end)
            value = rng.choice(["", "π🌍", "\n", "\t12345"])
            size = model.parts[-1][3] + 1 + len(value) - (b - a)
            self.assertTrue(model.edit_source(a, b, value, size))
            self.assertEqual(model.at(head), key)
            self.assertEqual(model.at(start), key)
            self.assertTrue(model.contains(start, start))
            self.assertFalse(model.contains(head, start))
            self.assertEqual(list(model.parts), list(Model(model.export()).parts))

    def test_reject_boundary_and_inconsistent_size(self):
        model = Model(dict(nbformat=4, cells=[blank(), blank()]))
        before = deepcopy(model.export())
        for a, b, size in [(0, 1, 6), (2, 4, 5), (2, 2, 999)]:
            self.assertFalse(model.edit_source(a, b, "", size))
        self.assertEqual(before, model.export())

    def test_snapshot_survives_edits_and_kernel_updates(self):
        model = Model(dict(nbformat=4, cells=[blank()]))
        session = Session(Mock())

        def output(value, **extra):
            session.apply(
                model.cells,
                dict(cell="c1", event="output", output=value, update=False, **extra),
            )

        output(dict(output_type="display_data", data={"text/plain": "1"}), display="x")
        output(dict(output_type="stream", name="stdout", text="one"))
        expected = deepcopy(model.export())
        snapshot = model.snapshot()
        output(dict(output_type="stream", name="stdout", text="two"))
        session.apply(
            model.cells,
            dict(
                cell="c1",
                event="output",
                display="x",
                update=True,
                output=dict(data={"text/plain": "2"}),
            ),
        )
        self.assertTrue(model.edit_source(2, 2, "a", 4))
        self.assertEqual(snapshot, expected)
        self.assertNotEqual(snapshot, model.export())


class Previews(unittest.TestCase):
    def test_stream_stays_local(self):
        outputs = Outputs(Mock(), PlanIndex())
        value = ["x" * 6000, "more"]
        self.assertEqual(len(stream_preview(value)), 6001)
        html = outputs.render(
            "a",
            [dict(output_type="stream", text=value, name="stderr")],
            {},
            SimpleNamespace(columns=80),
        )
        self.assertIn("Copy full output", html)
        self.assertIn("result error", html)
        outputs.session.worker.send.assert_not_called()
        self.assertEqual(value[-1], "more")

    def test_late_preview_cannot_replace_new_cell(self):
        outputs = Outputs(Mock(), PlanIndex())
        for i in range(20):
            outputs.preview("a", "render", output={"value": i})
        self.assertEqual(outputs.session.worker.send.call_count, 4)
        old = set(outputs.inflight)
        outputs.forget("a")
        outputs.collect()
        self.assertFalse(outputs.waiting)
        outputs.preview("b", "render", output={"value": 99})
        for key in old:
            outputs.complete(dict(key=key, text="obsolete"))
        self.assertFalse(outputs.index.dirty)
        self.assertEqual(outputs.session.worker.send.call_count, 5)
        outputs.complete(dict(key=next(iter(outputs.inflight)), text="current"))
        self.assertEqual(outputs.index.dirty, {"b"})


class Recovery(unittest.TestCase):
    def test_late_write_cannot_resurrect_discarded_draft(self):
        draft = Draft()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.json"
            draft.write(draft.reserve(), path, {"source": "a"})
            self.assertEqual(json.loads(path.read_text()), {"source": "a"})
            dump = json.dump

            def discard(data, file):
                dump(data, file)
                draft.write(draft.reserve(), path, None)

            with patch("core.recovery.json.dump", discard):
                draft.write(draft.reserve(), path, {"source": "b"})
            self.assertEqual(list(path.parent.iterdir()), [])
