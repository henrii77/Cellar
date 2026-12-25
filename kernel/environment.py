"""Provision the isolated worker environment on first use."""

import shutil
import subprocess
import sys
import threading
from pathlib import Path

import sublime

from ..core.runtime import ENV, HOME, PY, READY, ROOT, WAITING


def find_program(name):
    return shutil.which(name) or next(
        (
            str(Path(d).expanduser() / name)
            for d in ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
            if (Path(d).expanduser() / name).is_file()
        ),
        None,
    )


def ensure(callback):
    if READY.exists() and PY.exists():
        callback()
        return
    if WAITING:
        WAITING.append(callback)
        return
    if not sublime.ok_cancel_dialog(
        "Create a private SublBook environment and download Jupyter, pandas, Matplotlib and display dependencies? Your project environments stay unchanged.",
        "Set Up",
        "SublBook",
    ):
        return
    WAITING.append(callback)
    sublime.status_message("SublBook • Installing notebook tools…")

    def install():
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            uv = find_program("uv")
            py = find_program("python3") or find_program("python")
            cmd = [py, "-I", str(ROOT / "backend/setup_env.py"), str(ENV)]
            if uv:
                cmd.append(uv)
            with (HOME / "setup.log").open("w") as log:
                subprocess.run(
                    cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, check=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
            sublime.set_timeout(lambda: finish(None))
        except Exception as e:
            sublime.set_timeout(lambda msg=str(e): finish(msg))

    def finish(error):
        pending = WAITING[:]
        WAITING.clear()
        if error:
            sublime.error_message(
                "SublBook setup failed. Retry after checking Python or uv.\n"
                + error
                + "\n"
                + str(HOME / "setup.log")
            )
        else:
            for cb in pending:
                cb()

    threading.Thread(target=install, daemon=True).start()
