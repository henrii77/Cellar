"""Sublime input guards and view lifecycle."""

import sublime
import sublime_plugin

from ..core.runtime import BOOKS, COMMAND, COMPARISON, pref
from ..kernel.environment import ensure
from .document import open_book

R = sublime.Region


class SublBookEvents(sublime_plugin.EventListener):
    def on_load(self, v):
        self.auto(v)

    def on_post_save(self, v):
        # A new untitled buffer may have just acquired its .ipynb extension.
        self.auto(v)

    def on_activated(self, v):
        self.auto(v)
        self.hide_vintage_status(v)

    def hide_vintage_status(self, v):
        # Vintage writes its own status after selection and focus events.
        if v.id() in BOOKS and pref("keyboard") == "jupyter":

            def clear():
                if v.is_valid() and v.id() in BOOKS and pref("keyboard") == "jupyter":
                    v.erase_status("mode")

            sublime.set_timeout(clear)

    def auto(self, v):
        if COMPARISON:
            return
        path = v.file_name()
        if not path or not path.lower().endswith(".ipynb") or not pref("open_ipynb", True):
            return

        def load():
            if (
                not v.is_valid()
                or v.is_loading()
                or v.is_dirty()
                or not v.window()
                or not v.sheet()
                or v.sheet().is_transient()
            ):
                return
            if v.settings().get("subl_book_opened") or v.settings().get("is_widget"):
                return
            v.settings().set("subl_book_opened", True)
            ensure(lambda: open_book(v.window(), path, v))

        sublime.set_timeout(load, 125)

    def on_query_context(self, v, key, operator, operand, match_all):
        if not key.startswith(COMMAND + "_"):
            return
        key = key[len(COMMAND) + 1 :]
        if key not in ("vintage", "jupyter", "nav"):
            return
        if v.id() not in BOOKS:
            return False
        vintage = pref("keyboard", "jupyter") == "vintage"
        return {
            "vintage": vintage and bool(v.settings().get("command_mode")),
            "jupyter": not vintage,
            "nav": not vintage and bool(v.settings().get("subl_book_command")),
        }[key]

    def on_selection_modified(self, v):
        self.hide_vintage_status(v)
        d = BOOKS.get(v.id())
        if d and not d.muting and hasattr(d, "active_cell"):
            # The anchor stays in the starting cell even on a backwards drag.
            if len(v.sel()) == 1 and not d.invalid and not v.sel()[0].empty():
                region = v.sel()[0]
                a, b = d.model.clamp_selection(region.a, region.b)
                if (a, b) != (region.a, region.b):
                    v.sel().clear()
                    v.sel().add(R(a, b))
            # Skip cell padding during single-caret navigation.
            if len(v.sel()) == 1 and v.sel()[0].empty() and not d.invalid:
                pt = v.sel()[0].b
                prev = getattr(d, "last_caret", pt)
                d.last_caret = pt
                # Step across the non-editable spacer rows as one unit.
                parts = d.model.parts
                idx = d.model.locate(pt)
                key, _, start, end = parts[idx]
                if key in d.markdown_previews and v.is_read_only():
                    if pt != end + 1:
                        d.focus(key, scroll=False)
                        d.schedule()
                elif not start <= pt <= end:
                    if pt < start:
                        target = parts[idx - 1][3] if prev >= start and idx else start
                    else:
                        target = parts[idx + 1][2] if prev <= end and idx + 1 < len(parts) else end
                    d.last_caret = target
                    v.sel().clear()
                    v.sel().add(R(target))
                    d.schedule()
                    return
            if d.current() != d.active_cell or d.border_annotation_ends() != getattr(
                d, "annotation_ends", ()
            ):
                d.schedule()

    def on_post_text_command(self, v, command, args):
        if command in ("unfold", "unfold_all", "fold") and v.id() in BOOKS:
            BOOKS[v.id()].schedule()

    def on_text_command(self, v, command, args):
        doc = BOOKS.get(v.id())
        if doc and command == "select_all" and not doc.invalid and not doc.muting:
            return (COMMAND, {"action": "select_cell_source"})
        if doc and command in (
            "revert_hunk",
            "toggle_inline_diff",
            "show_at_center_diff",
            "show_diff_hunk",
        ):
            return (COMMAND, {"action": "noop"})
        if (
            doc
            and not doc.invalid
            and not doc.muting
            and command
            in (
                "copy",
                "cut",
                "paste",
                "paste_and_indent",
                "insert",
                "left_delete",
                "right_delete",
            )
        ):
            parts = doc.model.parts
            if any(not doc.model.contains(r.begin(), r.end()) for r in v.sel()):
                if command == "copy":
                    chunks = [
                        v.substr(R(max(r.begin(), start), min(r.end(), end)))
                        for r in v.sel()
                        for _, _, start, end in parts
                        if r.begin() <= end and start <= r.end()
                    ]
                    sublime.set_clipboard("\n\n".join(chunks))
                else:
                    sublime.status_message("SublBook • Edit within a cell or use cell controls.")
                return (COMMAND, {"action": "noop"})
        if doc and command in ("left_delete", "right_delete") and not doc.invalid:
            for selection in v.sel():
                if (
                    selection.empty()
                    and selection.b
                    == doc.model.parts[doc.model.locate(selection.b)][
                        2 if command == "left_delete" else 3
                    ]
                ):
                    return (COMMAND, {"action": "noop"})
        if doc and pref("keyboard") == "jupyter" and command == "exit_insert_mode":
            return (COMMAND + "_mode", dict(nav=True))
        if doc and command in (
            "save",
            "save_as",
            "save_file",
            "save_all",
            "prompt_save_as",
        ):
            return (
                COMMAND,
                {"action": "save_as" if command in ("save_as", "prompt_save_as") else "save"},
            )

    def on_window_command(self, w, command, args):
        v = w.active_view()
        doc = v and BOOKS.get(v.id())
        if doc and command in (
            "revert_hunk",
            "toggle_inline_diff",
            "show_at_center_diff",
            "show_diff_hunk",
        ):
            return (COMMAND + "_noop", {})
        if command == "save_all":
            for d in list(BOOKS.values()):
                if d.view.window() == w and d.saved != d.revision:
                    d.action("save")
        if not doc:
            return
        if command in ("save", "save_as", "prompt_save_as"):
            sublime.set_timeout(lambda: doc.action("save" if command == "save" else "save_as"))
            return (COMMAND + "_noop", {})
        if command in ("close", "close_file") and doc.revision != doc.saved:
            decision = sublime.yes_no_cancel_dialog(
                "Save changes to this notebook?", "Save", "Discard", "SublBook"
            )
            if decision == sublime.DIALOG_NO:
                doc.saved = doc.revision
                doc.backup()
                return
            if decision == sublime.DIALOG_YES:
                doc.closing = bool(doc.path)
                sublime.set_timeout(lambda: doc.action("save"))
            return (COMMAND + "_noop", {})

    def on_pre_close(self, v):
        doc = BOOKS.get(v.id())
        if doc:
            doc.backup()

    def on_close(self, v):
        doc = BOOKS.pop(v.id(), None)
        if doc:
            if hasattr(doc, "changes") and doc.changes.is_attached():
                doc.changes.detach()
            doc.session.worker.close()
