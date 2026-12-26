"""The only writer of structural edits and named cell spans."""

import sublime
import sublime_plugin

from ..core.runtime import COMMAND
from ..rendering.frames import can_defer_insert

R = sublime.Region


class Changes(sublime_plugin.TextChangeListener):
    """Attached explicitly after a notebook's initial projection."""

    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.attach(doc.view.buffer())

    def on_text_changed(self, changes):
        doc = self.doc
        if doc.muting:
            return
        if len(changes) == 1 and not doc.invalid and not doc.view.settings().get("mini_diff"):
            change = changes[0]
            if doc.model.edit_source(change.a.pt, change.b.pt, change.str, doc.view.size()):
                doc.changed(immediate=not can_defer_insert(doc, change))
                return
        doc.modified()

    def on_reload(self):
        self.doc.modified()

    on_revert = on_reload


def replace(doc, keys, target):
    v = doc.view
    viewport = v.viewport_position()
    old = doc.model.parts if v.size() else []
    body = doc.model.compose(keys)
    new = doc.model.parts

    # Keep unchanged cells, their folds and output anchors in the buffer.
    first = last = 0
    limit = min(len(old), len(new))
    while first < limit and old[first][0] == new[first][0]:
        first += 1
    while last < limit - first and old[-1 - last][0] == new[-1 - last][0]:
        last += 1

    def span(parts, size):
        if last:
            return parts[first][1], parts[-last][1]
        # At EOF the separator belongs to the changed suffix.
        start = parts[first][1] if first < len(parts) else size
        return max(0, start - 1) if first < len(parts) else start, size

    left, right = span(old, v.size())
    begin, end = span(new, len(body))
    readonly = v.is_read_only()
    doc.muting = True
    try:
        v.set_read_only(False)
        if left < right:
            v.unfold(R(left, right))
        v.run_command(COMMAND + "_replace", dict(body=body[begin:end], start=left, stop=right))
        doc.focus(target, scroll=False)
    finally:
        doc.muting = False
        v.set_read_only(readonly)
    if not readonly and v.settings().get("mini_diff"):
        doc.clear_marker(body)

    # Refresh decorations before measuring the new cell or scrolling.
    doc.align_pending = False
    doc.draw()
    v.set_viewport_position(viewport, False)
    doc.align_cell()


def body(doc):
    return doc.view.substr(R(0, doc.view.size()))


def sync(doc):
    try:
        body = doc.body()
        if not doc.view.is_read_only() and doc.view.settings().get("mini_diff"):
            doc.clear_marker(body)
        spans = (
            (r.begin(), r.end(), key)
            for key in doc.model.cells
            for r in doc.view.get_regions("subl_book.cell." + key)
        )
        doc.model.read(body, spans)
        doc.invalid = ""
        return True
    except ValueError as e:
        doc.invalid = str(e)
        return False


def apply_edit(doc, edit, body, start, stop):
    v = doc.view
    # Change the text and all named regions inside one native undo group.
    # Even identical sources can swap places with different outputs.
    v.erase(edit, R(start, v.size() if stop is None else stop))
    # Sublime otherwise expands literal tabs in existing notebook sources.
    settings = v.settings()
    translate = settings.get("translate_tabs_to_spaces")
    try:
        settings.set("translate_tabs_to_spaces", False)
        v.insert(edit, start, body)
    finally:
        settings.set("translate_tabs_to_spaces", translate)
    active = set(doc.model.keys())
    for key in doc.model.cells.keys() - active:
        v.erase_regions("subl_book.cell." + key)
    python = []
    for key, head, _, end in doc.model.parts:
        span = R(head, end + 1)
        v.add_regions("subl_book.cell." + key, [span], flags=sublime.HIDDEN)
        if doc.model.cells[key]["cell_type"] == "code":
            python.append(span)
    v.add_regions("subl_book.python", python, flags=sublime.HIDDEN)
