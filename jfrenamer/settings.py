"""Remember options between runs.

Windows: %APPDATA%\\JellyfinRenamer    Linux: ~/.config/JellyfinRenamer
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def app_dir() -> Path:
    base = (os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
            or os.path.join(Path.home(), ".config"))
    p = Path(base) / "JellyfinRenamer"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _file() -> Path:
    return app_dir() / "settings.json"


def load() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(data: dict) -> None:
    try:
        _file().write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
