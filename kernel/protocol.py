"""Subprocess transport. Only the main thread delivers events."""

import json
import queue
import subprocess
import sys
import threading

import sublime

from ..core.runtime import HOME, PY, ROOT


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
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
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
