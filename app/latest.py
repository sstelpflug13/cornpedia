"""Keeps a running site on one version of its own code.

The public site takes a new version without restarting. Each page file is read afresh on every
visit, unless someone else has the site open, but the modules it imports stay in memory from the
old version. A new page beside an old module, or the other way round, fails with an ImportError
on every visit until someone restarts the site. So each page calls ``load_latest`` before it
imports anything else from this project.

This module does not reload itself, so a change to it may need a restart.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import ModuleType

import streamlit as st
from streamlit import runtime

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("app", "cornpedia")
# Kept on ``sys``, because Streamlit's own file watcher may drop this module too, and halfway
# through an update. What is loaded would then be taken for the latest when it is not.
_KEPT = "_cornpedia_code"
if not hasattr(sys, _KEPT):
    setattr(sys, _KEPT, {"lock": threading.Lock(), "loaded": None})
_state = getattr(sys, _KEPT)


def _on_disk() -> tuple:
    """Changes whenever a file of the code, or a page template, does."""
    found = []
    for package in PACKAGES:
        for path in (ROOT / package).rglob("*"):
            if path.suffix in (".py", ".html", ".css", ".js"):
                try:
                    stat = path.stat()
                except FileNotFoundError:  # replaced this very moment
                    continue
                found.append((str(path), stat.st_ino, stat.st_mtime_ns, stat.st_size))
    return tuple(sorted(found))


def _forget_modules() -> bool:
    """True if there was anything to forget."""
    names = [n for n in sys.modules if n.split(".")[0] in PACKAGES and n not in ("app", __name__)]
    for name in names:
        sys.modules.pop(name, None)
    # "from app import theme" looks here before it imports. Streamlit's watcher drops a module
    # from sys.modules but leaves it here.
    package = vars(sys.modules["app"])
    held = [n for n, value in package.items() if isinstance(value, ModuleType) and value.__name__ != __name__]
    for name in held:
        del package[name]
    return bool(names or held)


def _forget_pages() -> None:
    """Streamlit keeps compiled page files while anyone has the site open, and has no public way to drop them."""
    if runtime.exists():
        try:
            runtime.get_instance()._script_cache.clear()
        except AttributeError:  # another Streamlit version. An update may then need a restart, but pages open
            pass


def load_latest() -> None:
    """If the files of the code changed, forget the old version and start this page again."""
    with _state["lock"]:
        now = _on_disk()
        if now == _state["loaded"]:
            return
        outdated = _forget_modules()
        _forget_pages()
        _state["loaded"] = now
    if outdated:
        st.rerun()  # this page file itself may be the old one


def code_version() -> int:
    """Differs between versions of the code. For keys of saved results."""
    return hash(_state["loaded"])
