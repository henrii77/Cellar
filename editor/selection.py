"""Cell navigation and visible viewport positioning."""

import sublime

R = sublime.Region


def focus(doc, k, scroll=True):
    # show() unfolds a region when asked to reveal a point inside it.
    # The end boundary still belongs to this cell and keeps its preview folded.
    _, _, start, end = next(part for part in doc.model.parts if part[0] == k)
    pos = end + 1 if k in doc.markdown_previews else start
    doc.view.sel().clear()
    doc.view.sel().add(R(pos))
    doc.last_caret = pos
    if not scroll:
        return
    if hasattr(doc, "active_cell") and doc.active_cell != k:
        doc.schedule()
    doc.view.show(pos, keep_to_left=True)
    if doc.view.settings().get("subl_book_command"):
        doc.align_pending = True
        doc.align_cell()


def align_cell(doc):
    v = doc.view
    if not v.is_valid() or not v.sel():
        return
    key = doc.current()
    _, head, start, end = next(p for p in doc.model.parts if p[0] == key)
    top = v.text_to_layout(head)[1]
    bottom = v.text_to_layout(end + 1)[1] + v.line_height()
    height = v.viewport_extent()[1]
    y = v.viewport_position()[1]
    if top < y or bottom > y + height:
        y = top if bottom - top > height else max(0, min(top, bottom - height) if top >= y else top)
    v.set_viewport_position((0, y), False)


def current(doc):
    return doc.model.at(doc.view.sel()[0].b if doc.view.sel() else 0)
