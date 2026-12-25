"""Install an opt-in comparison package alongside the existing SublBook."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def namespace(name):
    return name.replace("subl_book", "subl_book_next", 1) if name.startswith("subl_book") else name


def build(packages):
    if not (packages / "SublBook/SublBook.sublime-syntax").exists():
        raise SystemExit("The original SublBook package must be installed.")
    dest = packages / "ZSublBookV2"
    if dest.exists():
        raise SystemExit(f"{dest} already exists. Close V2 tabs and move that package aside first.")
    # Stage outside Packages so Sublime never loads a partial installation.
    with tempfile.TemporaryDirectory(dir=packages.parent) as stage:
        target = Path(stage)
        for name in ("sublbook.py", ".python-version"):
            shutil.copy2(ROOT / name, target / name)
        for name in ("core", "editor", "rendering", "kernel", "backend"):
            shutil.copytree(
                ROOT / name, target / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
            )
        shutil.copy2(ROOT / "SublBook.sublime-settings", target / "SublBookV2.sublime-settings")
        for name in ("Default.sublime-commands", "Default.sublime-keymap"):
            entries = json.loads((ROOT / name).read_text())
            for item in entries:
                item["command"] = namespace(item["command"])
                for context in item.get("context", []):
                    key = context["key"]
                    context["key"] = (
                        "setting.subl_book_next" if key == "setting.subl_book" else namespace(key)
                    )
                if "caption" in item:
                    item["caption"] = item["caption"].replace("SublBook", "SublBook V2", 1)
                    for key, value in item.get("args", {}).items():
                        if isinstance(value, str):
                            item["args"][key] = value.replace("/SublBook/", "/ZSublBookV2/").replace(
                                "SublBook.sublime-settings", "SublBookV2.sublime-settings"
                            )
            (target / name).write_text(json.dumps(entries, indent=2))
        target.rename(dest)
    print(dest)


if __name__ == "__main__":
    build(Path(sys.argv[1]).expanduser())
