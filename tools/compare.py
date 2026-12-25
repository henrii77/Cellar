"""Install an opt-in comparison package alongside the existing Cellar."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def namespace(name):
    return name.replace("cellar", "cellar_three", 1) if name.startswith("cellar") else name


def build(packages):
    if not (packages / "Cellar/Cellar.sublime-syntax").exists():
        raise SystemExit("The original Cellar package must be installed.")
    dest = packages / "ZCellarV3"
    if dest.exists():
        raise SystemExit(f"{dest} already exists. Close V3 tabs and move that package aside first.")
    # Stage outside Packages so Sublime never loads a partial installation.
    with tempfile.TemporaryDirectory(dir=packages.parent) as stage:
        target = Path(stage)
        for name in (
            "cellar.py",
            "table_layout.py",
            "text_layout.py",
            "notebook_colors.py",
            "markdown_preview.py",
            ".python-version",
        ):
            shutil.copy2(ROOT / name, target / name)
        for name in ("core", "editor", "rendering", "kernel", "backend"):
            shutil.copytree(
                ROOT / name, target / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
            )
        shutil.copy2(ROOT / "Cellar.sublime-settings", target / "CellarV3.sublime-settings")
        for name in ("Default.sublime-commands", "Default.sublime-keymap"):
            entries = json.loads((ROOT / name).read_text())
            for item in entries:
                item["command"] = namespace(item["command"])
                for context in item.get("context", []):
                    key = context["key"]
                    context["key"] = (
                        "setting.cellar_three" if key == "setting.cellar" else namespace(key)
                    )
                if "caption" in item:
                    item["caption"] = item["caption"].replace("Cellar:", "Cellar V3:")
                    for key, value in item.get("args", {}).items():
                        if isinstance(value, str):
                            item["args"][key] = value.replace("/Cellar/", "/ZCellarV3/").replace(
                                "Cellar.sublime-settings", "CellarV3.sublime-settings"
                            )
            (target / name).write_text(json.dumps(entries, indent=2))
        target.rename(dest)
    print(dest)


if __name__ == "__main__":
    build(Path(sys.argv[1]).expanduser())
