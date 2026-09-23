"""Путь к каталогу `resources/` — как при запуске из исходников, так и из

собранного PyInstaller-бинарника (`sys._MEIPASS`, см. `--add-data
resources:resources` в build_linux.sh/build_windows.ps1).
"""

from __future__ import annotations

import sys
from pathlib import Path


def resource_path(*parts: str) -> Path:
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    else:
        base = Path(__file__).resolve().parents[2]
    return base.joinpath("resources", *parts)
