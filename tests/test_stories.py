"""The stories on the home page must match the database they are counted from."""

import sqlite3

import pytest

from cornpedia.analysis.stories import stories
from cornpedia.config import DB_PATH


@pytest.fixture(scope="module")
def told():
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn, stories(conn)
    finally:
        conn.close()


def test_every_step_lights_lines_it_names(told):
    conn, tales = told
    known = {r[0] for r in conn.execute("SELECT id FROM inbreds")}
    for tale in tales:
        for text, ids in tale["steps"]:
            assert ids and set(ids) <= known, text


def test_fbll_reaches_both_companies(told):
    conn, tales = told
    _, home, entry, away = next(t for t in tales if t["title"].startswith("FBLL"))["steps"]
    names = dict(conn.execute("SELECT id, display_name FROM inbreds"))
    assert len(home[1]) > 100
    assert [names[i] for i in entry[1]] == ["FBLL", "NP2674", "EFX623"]
    assert set(entry[1][1:]) < set(away[1])


def test_family_of_b73_counts_the_lines_it_lights(told):
    family = next(t for t in told[1] if "B73" in t["title"])["steps"][-1]
    assert "{:,} lines descend".format(len(family[1]) - 1) in family[0]


def test_tassel_story_counts_the_lines_it_lights(told):
    steps = next(t for t in told[1] if t["title"].startswith("Tassels"))["steps"]
    assert len(steps) == 4
    for text, ids in steps:
        ss, nss = (int(n) for n in text.split("from ")[1].split(" lines")[0].split(" and "))
        assert ss + nss == len(set(ids)) and min(ss, nss) >= 15
