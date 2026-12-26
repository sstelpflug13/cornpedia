"""A running site moves to a new version of its code in one step."""

import subprocess
import sys

import pytest

from cornpedia.config import ROOT

PAGES = [ROOT / "app" / "Home.py", *sorted((ROOT / "app" / "pages").glob("*.py"))]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_every_page_asks_for_the_latest_code_first(page):
    ours = [line for line in page.read_text(encoding="utf-8").splitlines()
            if line.startswith(("from app", "import app", "from cornpedia", "import cornpedia", "load_latest()"))]
    assert ours[0] == "from app.latest import load_latest"
    assert ours[1].startswith("load_latest()")


def test_changed_code_is_loaded_again(tmp_path):
    """In its own process, because it forgets modules that other tests hold."""
    (tmp_path / "app").mkdir()
    (tmp_path / "cornpedia").mkdir()
    (tmp_path / "app" / "latest.py").write_text((ROOT / "app" / "latest.py").read_text(encoding="utf-8"))
    (tmp_path / "cornpedia" / "__init__.py").write_text("")
    (tmp_path / "cornpedia" / "part.py").write_text("OLD = 1\n")
    (tmp_path / "app" / "theme.py").write_text("from cornpedia.part import OLD as value\n")
    script = """
import pathlib, sys
sys.path.insert(0, ".")
sys.dont_write_bytecode = True
import streamlit
streamlit.rerun = lambda: None  # there is no page to start again here
from app.latest import code_version, load_latest
load_latest()
from app import theme
first, held = code_version(), theme
load_latest()
from app import theme
assert theme is held and code_version() == first
pathlib.Path("cornpedia/part.py").write_text("NEW = 'two'\\n")
pathlib.Path("app/theme.py").write_text("from cornpedia.part import NEW as value\\n")
load_latest()
from app import theme
assert theme.value == "two" and code_version() != first

# Streamlit's watcher drops this module halfway through an update, with an old module still loaded.
pathlib.Path("cornpedia/part.py").write_text("NEWEST = 'three'\\n")
pathlib.Path("app/theme.py").write_text("from cornpedia.part import NEWEST as value\\n")
del sys.modules["app.latest"], sys.modules["app.theme"]
del sys.modules["app"].latest  # and leaves the old theme attached to its package
from app.latest import load_latest
load_latest()
from app import theme
assert theme.value == "three"
"""
    done = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_compiled_pages_can_be_dropped():
    """This part of Streamlit is internal, so a new release may move it."""
    from streamlit.runtime import Runtime
    from streamlit.runtime.scriptrunner.script_cache import ScriptCache

    assert "_script_cache" in Runtime.__init__.__code__.co_names
    assert callable(ScriptCache.clear)


def test_pages_open_when_streamlit_keeps_no_such_cache(monkeypatch):
    from app import latest

    monkeypatch.setattr(latest.runtime, "exists", lambda: True)
    monkeypatch.setattr(latest.runtime, "get_instance", lambda: object())
    latest._forget_pages()
