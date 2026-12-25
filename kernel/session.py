"""Per-notebook kernel lifetime, execution queue and output reduction."""

from collections import defaultdict


class Session:
    def __init__(self, worker):
        self.worker = worker
        self.revisions = defaultdict(int)
        self.display = {}
        self.choice = None
        self.state = "Stopped"
        self.busy = 0
        self.running = None
        self.queued = set()
        self.failed = set()
        self.pending = None

    def submit(self, op, folder, cells=None):
        if op == "run":
            self.queued = {item["cell"] for item in cells}
        self.busy += 1
        self.worker.send(op, folder=folder, choice=self.choice, cells=cells or [])

    def finish(self):
        # A missing end event means the kernel or helper exited mid-cell.
        if self.running is not None:
            self.failed.add(self.running)
        self.running = None
        self.queued.clear()

    def apply(self, cells, t):
        ev = t["event"]
        k = t["cell"]
        cell = cells[k]
        if ev in ("begin", "clear"):
            self.running = k
            self.queued.discard(k)
            self.failed.discard(k)
            self.forget(k)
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
                for owner, prev in self.display[did]:
                    self.revisions[owner] += 1
                    prev.update(out)
            elif (
                out["output_type"] == "stream"
                and outputs
                and outputs[-1].get("name") == out["name"]
            ):
                previous = outputs[-1]["text"]
                if isinstance(previous, list):
                    previous = "".join(previous)
                outputs[-1]["text"] = previous + out["text"]
            else:
                outputs.append(out)
                if did:
                    self.display.setdefault(did, []).append((k, out))
        elif ev == "end":
            if t.get("failed"):
                self.failed.add(k)
            self.running = None

        self.revisions[k] += 1

    def forget(self, key):
        for display, items in list(self.display.items()):
            remaining = [entry for entry in items if entry[0] != key]
            if remaining:
                self.display[display] = remaining
            else:
                del self.display[display]
