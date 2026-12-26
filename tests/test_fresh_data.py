"""A new version of the site replaces its data files while it is running."""

import ast
import os
import shutil
import sqlite3
from pathlib import Path

import pytest

from app import dbconn
from cornpedia import grin, product_names
from cornpedia.config import DB_PATH, ROOT


@pytest.fixture
def copy(tmp_path, monkeypatch):
    if not DB_PATH.exists():
        pytest.skip("database not built")
    path = tmp_path / "site.sqlite"
    shutil.copy(DB_PATH, path)
    monkeypatch.setattr(dbconn, "DB_PATH", path)
    yield path
    dbconn._local.conn = None


def _swap(path: Path, name: str) -> None:
    """Put a changed database in place of the open one, as an update does."""
    new = path.with_suffix(".new")
    shutil.copy(DB_PATH, new)
    with sqlite3.connect(new) as conn:
        conn.execute("UPDATE inbreds SET display_name=? WHERE display_name='B73'", (name,))
    conn.close()
    os.replace(new, path)


def _names():
    return set(dbconn.cached_catalog(hide_stubs=True, hide_g2f_context=True)["display_name"])


def test_pages_read_a_replaced_database(copy):
    held = dbconn.get_conn()
    assert "B73" in _names() and dbconn.get_conn() is held
    _swap(copy, "B73 renamed")
    assert "B73 renamed" in _names() and "B73" not in _names()
    assert dbconn.get_conn().execute("SELECT 1 FROM inbreds WHERE display_name='B73 renamed'").fetchone()
    assert held.execute("SELECT COUNT(*) FROM inbreds").fetchone()[0]  # a page still using the old one can finish


def test_leftovers_of_the_old_database_do_no_harm(copy):
    writer = sqlite3.connect(copy)
    writer.execute("PRAGMA journal_mode = WAL")
    writer.execute("ALTER TABLE inbreds ADD COLUMN left_over TEXT")
    writer.commit()
    assert copy.with_name(copy.name + "-wal").stat().st_size
    _swap(copy, "B73 renamed")
    conn = dbconn.get_conn()
    assert conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert "B73 renamed" in _names()
    writer.close()


def test_a_page_leaves_no_files_beside_the_database(copy):
    dbconn.get_conn().execute("SELECT COUNT(*) FROM inbreds").fetchone()
    assert [p.name for p in copy.parent.iterdir()] == [copy.name]


def test_reading_does_not_look_like_an_update(copy):
    dbconn.get_conn().execute("SELECT COUNT(*) FROM inbreds").fetchone()
    first = dbconn.data_stamp()
    dbconn._local.conn = None
    dbconn.get_conn().execute("SELECT COUNT(*) FROM inbreds").fetchone()
    assert dbconn.data_stamp() == first


@pytest.mark.parametrize("module, constant, read", [
    (product_names, "NAMES_CSV", product_names.product_rows), (product_names, "NAMES_CSV", product_names.sold_as),
    (grin, "PHOTOS", grin._accessions),
])
def test_lists_are_read_again_once_replaced(tmp_path, monkeypatch, module, constant, read):
    path = tmp_path / "list.csv"
    lines = getattr(module, constant).read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines), encoding="utf-8")
    monkeypatch.setattr(module, constant, path)
    before = len(read())
    path.write_text("".join(lines[:10]), encoding="utf-8")
    assert 0 < len(read()) < before


def test_every_cached_function_takes_the_stamp():
    found = 0
    for path in (ROOT / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and any("cache" in ast.unparse(d) for d in node.decorator_list):
                found += 1
                assert node.args.args and node.args.args[0].arg == "stamp", "{}: {}".format(path.name, node.name)
    assert found >= 13
