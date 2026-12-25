"""Atomic draft publication. Only the newest requested snapshot may win."""

import json
import os
import tempfile
import threading
from pathlib import Path


class Draft:
    def __init__(self):
        self.lock = threading.Lock()
        self.generation = 0

    def reserve(self):
        with self.lock:
            self.generation += 1
            return self.generation

    def write(self, generation, path, data):
        with self.lock:
            if generation != self.generation:
                return
            if data is None:
                path.unlink(missing_ok=True)
                return
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
            with self.lock:
                if generation == self.generation:
                    os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
