"""Package paths and open notebook registry shared by Sublime entry points."""

import os
from pathlib import Path

import sublime

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT.parent.parent / "Cellar"
ENV = HOME / "environment"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
READY = ENV / "cellar-ready-v1"
BOOKS = {}
WAITING = []

COMPARISON = ROOT.name == "ZCellarV3"
SETTING = "CellarV3.sublime-settings" if COMPARISON else "Cellar.sublime-settings"
RECOVERY = HOME / ("recovery-v3" if COMPARISON else "recovery")
COMMAND = "cellar_three" if COMPARISON else "cellar"


def pref(name, default=None):
    return sublime.load_settings(SETTING).get(name, default)
