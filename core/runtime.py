"""Package paths and open notebook registry shared by Sublime entry points."""

import os
from pathlib import Path

import sublime

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT.parent.parent / "SublBook"
ENV = HOME / "environment"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
READY = ENV / "sublbook-ready-v1"
BOOKS = {}
WAITING = []

COMPARISON = ROOT.name == "ZSublBookV2"
SETTING = "SublBookV2.sublime-settings" if COMPARISON else "SublBook.sublime-settings"
RECOVERY = HOME / ("recovery-v2" if COMPARISON else "recovery")
COMMAND = "subl_book_next" if COMPARISON else "subl_book"


def pref(name, default=None):
    return sublime.load_settings(SETTING).get(name, default)
