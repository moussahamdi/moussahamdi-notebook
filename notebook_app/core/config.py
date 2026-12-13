"""Application path resolution and filesystem configuration."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def get_asset_path(filename: str) -> Path:
    """Resolve an asset path whether running from source or a PyInstaller bundle."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS) / "notebook_app" / "assets"
        if (base / filename).exists():
            return base / filename
    return Path(__file__).resolve().parent.parent / "assets" / filename


def get_data_dir() -> Path:
    """Return (and ensure) the user data directory for SQLite and media files."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.txt").is_file() or (exe_dir / "data").is_dir():
            d = exe_dir / "data"
            d.mkdir(parents=True, exist_ok=True)
            return d
    env_dir = os.environ.get("MOUSSAHAMDI_NOTEBOOK_DATA_DIR", "").strip()
    if env_dir:
        d = Path(env_dir).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        return d
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        d = base / "MOUSSAHAMDI" / "Notebook"
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "MOUSSAHAMDI Notebook"
    else:
        d = Path.home() / ".local" / "share" / "moussahamdi-notebook"
    d.mkdir(parents=True, exist_ok=True)
    return d
