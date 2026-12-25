import unittest
from unittest.mock import Mock

from core.notebook import blank
from kernel.session import Session


class Execution(unittest.TestCase):
    def setUp(self):
        self.cells = {"a": blank(), "b": blank()}
        self.session = Session(Mock())

    def send(self, event, key="a", **kwargs):
        self.session.apply(self.cells, dict(event=event, cell=key, **kwargs))

    def test_queue_and_aborted_execution(self):
        s = self.session
        s.submit("run", "/tmp", [{"cell": k} for k in self.cells])
        self.send("begin")
        self.assertEqual(s.queued, {"b"})
        self.assertEqual(s.running, "a")
        s.finish()
        self.assertEqual(s.failed, {"a"})
        self.assertFalse(s.queued)
        self.assertIsNone(s.running)

    def test_streams_and_execution_count(self):
        self.send("begin")
        self.send("count", count=3)
        for value in ("hello", " world"):
            self.send(
                "output", output=dict(output_type="stream", name="stdout", text=value), update=False
            )
        self.send("end")
        self.assertEqual(self.cells["a"]["outputs"][0]["text"], "hello world")
        self.assertEqual(self.cells["a"]["execution_count"], 3)

    def test_display_update_invalidates_original_owner(self):
        self.send(
            "output",
            output=dict(output_type="display_data", data={"text/plain": "one"}),
            display="id",
            update=False,
        )
        before = self.session.revisions["a"]
        self.send("output", "b", output={"data": {"text/plain": "two"}}, display="id", update=True)
        self.assertEqual(self.cells["a"]["outputs"][0]["data"]["text/plain"], "two")
        self.assertGreater(self.session.revisions["a"], before)
        self.send("clear")
        self.assertNotIn("id", self.session.display)
