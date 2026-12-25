"""Bootstrap only the plugin environment. Never install into the active project."""

import os
import subprocess
import sys
from pathlib import Path


def install(root, uv=None):
    root = Path(root)
    python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    requirements = str(Path(__file__).with_name("requirements.txt"))

    def run(*args):
        subprocess.run(
            list(map(str, args)), check=True, stdin=subprocess.DEVNULL, cwd=Path(__file__).parent,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )

    if uv:
        if not python.is_file():
            run(uv, "venv", "--python", "3.13", root)
        run(uv, "pip", "install", "--python", python, "-r", requirements)
    else:
        if sys.version_info < (3, 10):
            raise RuntimeError("Install uv or Python 3.10+ first.")
        if not python.is_file():
            run(sys.executable, "-I", "-m", "venv", root)
        run(python, "-I", "-m", "pip", "install", "-r", requirements)
    run(
        python,
        "-I",
        "-c",
        "import jupyter_client,nbformat,ipykernel,PIL,bs4,matplotlib,pandas",
    )
    (root / "sublbook-ready-v1").touch()


if __name__ == "__main__":
    install(*sys.argv[1:])
