"""What a visitor asks for is what opens, and nothing else stands in for it."""

import re
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from app import theme
from cornpedia.db import connect
from cornpedia.product_names import product_rows
from cornpedia.queries import get_hybrid, get_inbred, search_lookup
from cornpedia.viz.family_tree import build_ancestor_tree, tree_svg

APP = Path(__file__).resolve().parents[1] / "app"


@pytest.fixture(scope="module")
def conn():
    return connect()


@pytest.mark.parametrize("open_it, page, address", [
    (theme.open_hybrid, "pages/2_Hybrid.py", {"hybrid": "x08d492"}),
    (theme.open_inbred, "pages/0_Dossier.py", {"slug": "x08d492"}),
])
def test_open_buttons_carry_the_record_to_the_next_page(monkeypatch, open_it, page, address):
    """Changing page clears the address, so P1197 used to open as the first hybrid on file."""
    calls = []
    monkeypatch.setattr(st, "switch_page", lambda page, **kwargs: calls.append((page, kwargs)))
    open_it("x08d492")
    assert calls == [(page, {"query_params": address})]


def test_a_page_change_always_names_its_record():
    for path in APP.rglob("*.py"):
        for call in re.findall(r"st\.switch_page\(.*", path.read_text()):
            assert "query_params=" in call, path


def _open(page, **address):
    at = AppTest.from_file(str(APP / "pages" / page), default_timeout=60)
    for key, value in address.items():
        at.query_params[key] = value
    at.run()
    assert not at.exception
    return at, " ".join(m.value for m in at.markdown if m.value.startswith("<h1>"))


@pytest.mark.parametrize("asked", ["x08d492", "X08D492", "P1197"])
def test_a_hybrid_opens_by_code_or_product_name(asked):
    assert "<h1>X08D492</h1>" in _open("2_Hybrid.py", hybrid=asked)[1]


@pytest.mark.parametrize("page, key", [("2_Hybrid.py", "hybrid"), ("0_Dossier.py", "slug")])
@pytest.mark.parametrize("asked", ["no-such-name", "<img src=x onerror=alert(1)>", "`**bold**"])
def test_an_unknown_name_is_said_to_be_unknown(page, key, asked):
    at, heading = _open(page, **{key: asked})
    assert not heading
    assert "is on file" in at.warning[0].value
    assert at.warning[0].value.count("`") == 2


def test_every_product_name_opens_its_own_hybrid(conn):
    for row in product_rows():
        if row["hybrid"]:
            assert get_hybrid(conn, row["product"])["name"] == row["hybrid"], row["product"]


@pytest.mark.parametrize("name", ["787", "V3", "X12302", "CH011002"])
def test_the_name_typed_is_the_first_hit(conn, name):
    assert search_lookup(conn, name, limit=8).iloc[0]["name"] == name


def test_a_tree_on_the_hybrid_page_leads_to_the_lines_own_page(conn):
    tree = build_ancestor_tree(conn, get_inbred(conn, "ph1v69"), max_depth=2)
    links = re.findall(r'href="([^"]*)"', tree_svg(tree, page="/Dossier"))
    assert links and all(link.startswith("/Dossier?slug=") for link in links)


def test_pages_cannot_write_to_the_database():
    from app.dbconn import get_conn

    with pytest.raises(Exception, match="readonly"):
        get_conn().execute("DELETE FROM meta")
