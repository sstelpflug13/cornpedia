from cornpedia.config import DB_PATH
from cornpedia.product_names import SOURCES, decode, hybrids_matching, names_for, product_rows
from cornpedia.queries import hybrid_catalog, search_lookup
from scripts.build_product_names import match

import sqlite3

import pytest


@pytest.fixture
def db():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def test_p1197_decodes_to_its_patent_and_parents(db):
    how, rows = decode("p1197")
    assert how == "listed" and {r["hybrid"] for r in rows} == {"X08D492"}
    row = hybrid_catalog(db, "P1197").iloc[0]
    assert (row["name"], row["pedigree_raw"], row["patent_no"]) == ("X08D492", "PH1V69 / PH1V5T", "9282702")
    assert "P1197" in row["sold_as"]
    assert search_lookup(db, "P1197").iloc[0]["name"] == "X08D492"


def test_every_linked_hybrid_is_on_file_with_a_patent(db):
    patented = {r[0] for r in db.execute("SELECT name FROM hybrids WHERE patent_no IS NOT NULL")}
    rows = product_rows()
    assert {r["hybrid"] for r in rows if r["hybrid"]} <= patented
    assert {r["source"] for r in rows} == set(SOURCES)
    assert all(r["product"] and r["code"] and r["record"].isdigit() for r in rows)


def test_an_unlisted_trait_version_is_flagged():
    how, rows = decode("P1197AM")
    assert how == "other version" and {r["hybrid"] for r in rows} == {"X08D492"}
    assert decode("P9400")[1][0]["code"] != decode("P9400Y")[1][0]["code"]
    assert decode("") == (None, []) and decode("B73") == (None, []) and hybrids_matching("-") == []


def test_matching_keeps_the_trait_code_and_drops_known_errors():
    pairs = [("P1197yhr", "X08d492yhr", "oecd", "1"), ("P9037", "X08d453", "oecd", "2"),
             ("31G66", "PR31G66", "oecd", "3"), ("PH2VE", "2VE", "oecd", "4"), ("P9400", "x6p942", "cpvo", "5")]
    assert match(pairs, {"X08D492": "X08D492", "X08D453": "X08D453", "31G66": "31G66"}) == [
        ("P1197YHR", "X08D492YHR", "X08D492", "oecd", "1"),
        ("P9400", "X6P942", "", "cpvo", "5"),
        ("PR31G66", "31G66", "31G66", "oecd", "3"),
    ]


def test_names_for_a_hybrid():
    assert "P1197" in {r["product"] for r in names_for("X08D492")} and names_for("nothing") == []
