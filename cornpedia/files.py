"""Telling when a data file has been replaced."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

Stamp = Optional[Tuple[int, int, int]]


def file_stamp(path: Path) -> Stamp:
    """Changes whenever the file is replaced or edited. None while there is no file."""
    try:
        found = path.stat()
    except FileNotFoundError:
        return None
    return found.st_ino, found.st_mtime_ns, found.st_size
