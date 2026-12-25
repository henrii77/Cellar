"""SublBook command registration. All per-view state lives in editor.document."""

import json
import os

import sublime
import sublime_plugin

from .core.runtime import BOOKS, COMMAND, COMPARISON, RECOVERY, SETTING, pref
from .editor.document import open_book
from .editor.events import SublBookEvents as SublBookEvents
from .editor.projection import apply_edit
from .kernel.environment import ensure
from .rendering.theme import apply_scheme


class SublBookRebuildCommand(sublime_plugin.TextCommand):
    def run(self, edit):
        doc = BOOKS.get(self.view.id())
        if doc:
            doc.rebuild()

    def is_enabled(self):
        return self.view.id() in BOOKS


class SublBookReplaceCommand(sublime_plugin.TextCommand):
    def run(self, edit, body, start=0, stop=None):
        v = self.view
        doc = BOOKS.get(v.id())
        if not doc or not doc.muting:
            return
        apply_edit(doc, edit, body, start, stop)


class SublBookCommand(sublime_plugin.TextCommand):
    def run(self, edit, action):
        d = BOOKS.get(self.view.id())
        if d:
            d.action(action)

    def is_enabled(self, action):
        return self.view.id() in BOOKS


class SublBookHistoryCommand(sublime_plugin.WindowCommand):
    def run(self, redo=False):
        v = self.window.active_view()
        if not v or v.id() not in BOOKS or not v.settings().get("subl_book_command"):
            return
        # Undo must run outside a TextCommand edit group. Sublime restores
        # the region changes in the same transaction as the source.
        v.set_read_only(False)
        try:
            v.run_command("redo" if redo else "undo")
        finally:
            v.set_read_only(True)
        BOOKS[v.id()].schedule()


class SublBookOpenCommand(sublime_plugin.WindowCommand):
    def run(self, new=False, path=None, recover=False):
        if recover:
            files = sorted(RECOVERY.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
            files = [f for f in files if all(d.recovery != f for d in BOOKS.values())]
            if not files:
                sublime.status_message("SublBook • No closed drafts to recover")
                return
            labels = [
                json.loads(f.read_text(encoding="utf-8")).get("path") or "Untitled notebook"
                for f in files
            ]
            self.window.show_quick_panel(
                labels,
                lambda i: (
                    ensure(
                        lambda: open_book(
                            self.window,
                            labels[i] if os.path.isabs(labels[i]) else None,
                            backup=files[i],
                        )
                    )
                    if i >= 0
                    else None
                ),
            )
        elif new or path:
            ensure(lambda: open_book(self.window, path))
        else:
            sublime.open_dialog(
                lambda p: ensure(lambda: open_book(self.window, p)) if p else None,
                [("Notebook", ["ipynb"])],
            )


class SublBookPresetCommand(sublime_plugin.WindowCommand):
    def run(self, keyboard):
        s = sublime.load_settings(SETTING)
        s.set("keyboard", keyboard)
        sublime.save_settings(SETTING)
        for doc in BOOKS.values():
            if doc.view.settings().get("subl_book_command"):
                doc.clear_marker()
                doc.view.set_read_only(False)
                doc.view.erase_status("subl_book.mode")
            for key in list(doc.markdown_previews):
                doc.edit_markdown(key)
            doc.view.settings().erase("subl_book_command")
            doc.notebook_gutter()
            apply_scheme(doc.view)
            doc.view.erase_status("subl_book.mode")
            if keyboard == "jupyter":
                doc.view.run_command(COMMAND + "_mode", dict(nav=True))
            elif doc.view.settings().get("vintage_start_in_command_mode"):
                doc.view.run_command("exit_insert_mode")
        sublime.status_message("SublBook • " + keyboard.title() + " keys")


class SublBookNoopCommand(sublime_plugin.WindowCommand):
    def run(self):
        pass


class SublBookModeCommand(sublime_plugin.TextCommand):
    def run(self, edit, nav):
        v = self.view
        doc = BOOKS.get(v.id())
        if not doc:
            return
        if pref("keyboard") == "jupyter":
            if v.settings().get("command_mode"):
                v.run_command("enter_insert_mode")
                v.run_command("unmark_undo_groups_for_gluing")
            v.settings().set("command_mode", False)
            v.settings().set("inverse_caret_state", False)
            v.erase_status("mode")
        v.settings().set("subl_book_command", nav)
        apply_scheme(v)
        if not nav:
            doc.edit_markdown(doc.current())
            doc.clear_marker()
        v.set_read_only(nav)
        if not nav and v.settings().get("command_mode"):
            v.run_command("enter_insert_mode")
        if pref("keyboard") == "jupyter":
            v.set_status("subl_book.mode", "Cell navigation" if nav else "Editing cell")
            doc.schedule()
            if nav and not doc.invalid:
                if v.has_non_empty_selection_region():
                    doc.focus(doc.current())
                doc.align_cell()
        else:
            v.erase_status("subl_book.mode")


# Sublime derives the command ID from the class name. The opt-in comparison
# package has its own command IDs, key contexts and settings.
if COMPARISON:
    for _name, _command in list(globals().items()):
        if _name.startswith("SublBook") and _name.endswith("Command"):
            _command.__name__ = _name.replace("SublBook", "SublBookNext", 1)


def plugin_unloaded():
    for doc in list(BOOKS.values()):
        if doc.view.is_valid():
            doc.renderer.clear()
            doc.view.reset_reference_document()
            doc.backup()
        if hasattr(doc, "changes") and doc.changes.is_attached():
            doc.changes.detach()
        doc.session.worker.close()
    BOOKS.clear()
