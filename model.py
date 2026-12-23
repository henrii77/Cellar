"""The editor is a projection. Only export() produces notebook JSON."""

import re
import uuid

HEADER = re.compile(r"^# %% \[(code|markdown|raw)\] (c[0-9a-f]+)$", re.M)


# Non-printing separator only in the editor projection. Never exported to Jupyter.
PAD = "\u2063"


def text(value):
    return "".join(value) if isinstance(value, list) else value


def blank(kind="code"):
    cell = dict(cell_type=kind, metadata={}, source="")
    if kind == "code":
        cell.update(outputs=[], execution_count=None)
    return cell


def heading(kind, key):
    return "# %% [" + kind + "] " + key


class Model:
    def __init__(self, book):
        if book.get("nbformat") != 4 or not isinstance(book.get("cells"), list):
            raise ValueError("Cellar opens Jupyter notebook format 4.")
        self.book = book
        self.cells = {}
        self.parts = []
        self.count = 0
        self.ids = {c.get("id") for c in book["cells"]}
        for cell in book["cells"]:
            if cell.get("cell_type") not in ("code", "markdown", "raw"):
                raise ValueError("Unsupported cell type. Original file left intact.")
            self.add(cell)
        if not self.cells:
            self.add(blank())
        self.read(self.compose(list(self.cells)))

    def add(self, cell):
        if self.book.get("nbformat_minor", 0) >= 5 and not cell.get("id"):
            new_id = uuid.uuid4().hex
            while new_id in self.ids:
                new_id = uuid.uuid4().hex
            cell["id"] = new_id
            self.ids.add(new_id)
        self.count += 1
        key = "c%x" % self.count
        self.cells[key] = cell
        return key

    def compose(self, keys):
        chunks = []
        for k in keys:
            kind = self.cells[k]["cell_type"]
            source = text(self.cells[k]["source"])
            if kind == "code":
                source = PAD + "\n" + source + "\n" + PAD
            chunks.append(heading(kind, k) + "\n" + source)
        return "\n".join(chunks)

    def read(self, body):
        headers = list(HEADER.finditer(body))
        if not headers or headers[0].start() != 0:
            raise ValueError("Restore the first cell header with Undo before saving.")
        parts = []
        seen = set()
        for i, h in enumerate(headers):
            kind, key = h.groups()
            if key in seen or key not in self.cells or kind != self.cells[key]["cell_type"]:
                raise ValueError("Unexpected cell header. Undo the edit and use the cell controls.")
            seen.add(key)
            stop = headers[i + 1].start() - 1 if i + 1 < len(headers) else len(body)
            if stop < h.end() + 1:
                raise ValueError("Each cell header needs a separate source line.")
            start = h.end() + 1
            if kind == "code":
                if (
                    stop - start < 4
                    or body[start : start + 2] != PAD + "\n"
                    or body[stop - 2 : stop] != "\n" + PAD
                ):
                    raise ValueError("Cell spacing changed. Undo the edit before continuing.")
                start += 2
                stop -= 2
            parts.append((key, h.start(), start, stop))
        self.parts = parts
        for k, _, start, end in parts:
            source = body[start:end]
            cell = self.cells[k]
            if source != text(cell["source"]):
                cell["source"] = source

    def export(self):
        return dict(self.book, cells=[self.cells[k] for k, _, _, _ in self.parts])

    def keys(self):
        return [p[0] for p in self.parts]

    def at(self, point):
        return next(
            (k for k, head, _, _ in reversed(self.parts) if head <= point), self.parts[0][0]
        )
