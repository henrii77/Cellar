"""Notebook file operations and atomic draft backups."""

import hashlib
import os
from pathlib import Path

import sublime

from .runtime import BOOKS


def sha(path):
    return (
        hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if path and Path(path).exists()
        else None
    )


def backup(doc, background=False):
    draft, path = doc.draft, doc.recovery
    generation = draft.reserve()
    if doc.saved == doc.revision:
        draft.write(generation, path, None)
        return
    data = dict(
        path=doc.path,
        digest=doc.digest,
        book=doc.model.snapshot(),
        body=doc.body() if doc.invalid else None,
        keys=doc.model.keys(),
    )
    if background:
        sublime.set_timeout_async(lambda: draft.write(generation, path, data))
    else:
        # Closing and unloading must finish recovery before releasing the view.
        draft.write(generation, path, data)


def save(doc, as_new=False):
    if doc.saving:
        return
    missing = doc.known - set(doc.model.keys()) - doc.structural
    if missing:
        if not sublime.ok_cancel_dialog(
            "An edit removed %d cell boundary or boundaries. This may merge code or remove outputs. Undo to restore them, or confirm the new structure."
            % len(missing),
            "Save Changes",
        ):
            doc.closing = False
            return
    if not doc.path or as_new:
        doc.closing = False
        sublime.save_dialog(
            lambda path: write(doc, path),
            [("Jupyter Notebook", ["ipynb"])],
            directory=doc.folder(),
            name=os.path.basename(doc.path or "Untitled.ipynb"),
            extension="ipynb",
        )
    else:
        write(doc, doc.path)


def write(doc, path):
    if not path or doc.saving or not doc.sync():
        return
    if not path.lower().endswith(".ipynb"):
        path += ".ipynb"
    path = os.path.realpath(path)
    if any(other is not doc and other.path == path for other in BOOKS.values()):
        sublime.error_message("That notebook is open in another tab.")
        return
    if (
        path != doc.path
        and os.path.exists(path)
        and not sublime.ok_cancel_dialog("Replace " + path + "?", "Replace")
    ):
        return
    doc.saving = True
    doc.session.worker.send(
        "save",
        path=path,
        book=doc.model.snapshot(),
        expected=doc.digest if path == doc.path else sha(path),
        revision=doc.revision,
    )
