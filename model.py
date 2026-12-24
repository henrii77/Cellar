"""The editor is a projection. Only export() produces notebook JSON."""

import uuid

# Sublime's syntax engine reads text, not named regions. One character on
# the top padding row selects an embedding. It carries no cell identity.
LANGUAGE = {"code": "\u2063", "markdown": "\u2062", "raw": "\u2061"}


def python_source(body, spans):
    """Mask everything outside Python source without shifting LSP rows."""
    chunks = []
    offset = 0
    for head, stop in spans:
        start, end = head + 2, stop - 1
        if start < offset or end < start or stop > len(body):
            return ""
        chunks.extend(("\n" * body.count("\n", offset, start), body[start:end]))
        offset = end
    chunks.append("\n" * body.count("\n", offset))
    return "".join(chunks)


def text(value):
    return "".join(value) if isinstance(value, list) else value


def blank(kind="code"):
    cell = dict(cell_type=kind, metadata={}, source="")
    if kind == "code":
        cell.update(outputs=[], execution_count=None)
    return cell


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
        self.compose(list(self.cells))

    def _ensure_id(self, cell):
        if not cell.get("id"):
            new_id = uuid.uuid4().hex
            while new_id in self.ids:
                new_id = uuid.uuid4().hex
            cell["id"] = new_id
            self.ids.add(new_id)

    def add(self, cell):
        if self.book.get("nbformat_minor", 0) >= 5:
            self._ensure_id(cell)
        self.count += 1
        key = "c%x" % self.count
        self.cells[key] = cell
        return key

    def compose(self, keys):
        chunks = []
        parts = []
        head = 0
        for key in keys:
            cell = self.cells[key]
            source = text(cell["source"])
            start = head + 2
            end = start + len(source)
            chunks.append(LANGUAGE[cell["cell_type"]] + "\n" + source + "\n")
            parts.append((key, head, start, end))
            head = end + 2
        self.parts = parts
        return "\n".join(chunks)

    def read(self, body, spans):
        # Validate every region before changing any source or cell ordering.
        parts = []
        expected = 0
        seen = set()
        error = "Cell spacing changed. Undo the edit before running or saving."
        for head, stop, key in sorted(spans):
            if (
                key in seen
                or key not in self.cells
                or head != expected
                or stop > len(body)
            ):
                raise ValueError(error)
            seen.add(key)
            hint = LANGUAGE[self.cells[key]["cell_type"]]
            if (
                stop < head + 3
                or body[head : head + 2] != hint + "\n"
                or body[stop - 1] != "\n"
                or (head and body[head - 1] != "\n")
            ):
                raise ValueError(error)
            parts.append((key, head, head + 2, stop - 1))
            expected = stop + 1
        if not parts or expected != len(body) + 1:
            raise ValueError(error)
        self.parts = parts
        for k, _, start, end in parts:
            source = body[start:end]
            cell = self.cells[k]
            if source != text(cell["source"]):
                cell["source"] = source

    def export(self):
        cells = [self.cells[k] for k, _, _, _ in self.parts]
        book = dict(self.book, cells=cells)
        # Some exporters write 4.5 cell IDs under an older schema. Keep those
        # IDs and fill gaps once so backups and subsequent saves agree.
        if book.get("nbformat_minor", 0) < 5 and any("id" in cell for cell in cells):
            book["nbformat_minor"] = 5
            for cell in cells:
                self._ensure_id(cell)
        return book

    def keys(self):
        return [p[0] for p in self.parts]

    def at(self, point):
        return next(
            (k for k, head, _, _ in reversed(self.parts) if head <= point),
            self.parts[0][0],
        )
