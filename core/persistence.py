"""Notebook file operations and atomic draft backups."""

import hashlib
import json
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


def backup(doc):
    if doc.saved == doc.revision:
        doc.recovery.unlink(missing_ok=True)
        return
    doc.recovery.parent.mkdir(parents=True, exist_ok=True)
    tmp = doc.recovery.with_suffix(".tmp")
    with os.fdopen(
        os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "w", encoding="utf-8"
    ) as f:
        json.dump(
            dict(
                path=doc.path,
                digest=doc.digest,
                book=doc.model.export(),
                body=doc.body() if doc.invalid else None,
                keys=doc.model.keys(),
            ),
            f,
        )
    os.replace(tmp, doc.recovery)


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
        book=json.loads(json.dumps(doc.model.export())),
        expected=doc.digest if path == doc.path else sha(path),
        revision=doc.revision,
    )
