import sqlite3

import pytest

from cornpedia import maturity
from cornpedia.config import DB_PATH
from cornpedia.ingest.maturity import fill_estimates, fill_printed, load, read_printed
from cornpedia.names import maturity_range, read_maturity


@pytest.mark.parametrize("text, expected", [
    ("112", (112, "number")), ("93-97", (95, "range")), ("101 - 102", (101.5, "range")),
    ("108-100", (104, "range")), ("MED EARLY", (100, "word")), ("Med. Late", (114, "word")),
    ("MEDIUM", (108, "word")), ("95-120", (None, None)), ("126-140", (None, None)), (".", (None, None)),
])
def test_printed_maturities(text, expected):
    assert read_maturity(text) == expected


def test_range_ends_come_lowest_first():
    assert maturity_range("90-85") == (85, 90)
    assert maturity_range("112") is None


@pytest.fixture
def small():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE inbreds (id INTEGER PRIMARY KEY, display_name, maturity_raw, maturity_rm, maturity_basis,
            maturity_est, maturity_est_from, maturity_est_n, maturity_est_low, maturity_est_high,
            female_parent_id, male_parent_id, is_stub DEFAULT 0);
        CREATE TABLE hybrids (female_id, male_id, maturity_raw);
        INSERT INTO inbreds (id, display_name, maturity_raw, female_parent_id, male_parent_id) VALUES
            (1, 'A', '100', NULL, NULL), (2, 'B', '108-112', NULL, NULL), (3, 'CHILD', NULL, 1, 2),
            (4, 'GRANDCHILD', NULL, 3, 1), (5, 'EARLY1', 'EARLY', NULL, NULL), (6, 'LISTED', '93-97', NULL, NULL), (7, 'RANGED', '98-102', 1, 2);
        INSERT INTO hybrids VALUES (5, 1, '96'), (5, 2, '98'), (5, NULL, 'EARLY'), (7, NULL, '104'), (7, NULL, '106');
    """)
    return conn


def test_printed_beats_estimate_and_estimates_never_chain(small):
    rows = [dict(line="LISTED", kind="hybrid RM", low="98", high="98", hybrid="")]
    fill_printed(small, rows)
    fill_estimates(small, rows)
    small.row_factory = sqlite3.Row
    line = {r["display_name"]: dict(r) for r in small.execute("SELECT * FROM inbreds")}
    assert maturity.best(line["LISTED"]) == (98, "Printed")
    assert maturity.best(line["B"]) == (98, "Estimated from 1 hybrid") and line["B"]["maturity_rm"] == 110
    assert maturity.best(line["RANGED"]) == (105, "Estimated from 2 hybrids")
    assert "98-102" in maturity.explain(line["RANGED"])
    assert maturity.best(line["CHILD"]) == (105, "Estimated from both parents")
    assert line["CHILD"]["maturity_rm"] is None
    assert maturity.best(line["GRANDCHILD"]) == (None, "")
    assert maturity.best(line["EARLY1"]) == (97, "Estimated from 2 hybrids")
    assert maturity.short(line["EARLY1"]) == "≈97" and "EARLY" in maturity.explain(line["EARLY1"])


@pytest.fixture(scope="module")
def real():
    conn = sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def test_i294213_is_estimated_near_111_and_off_patent(real):
    line = dict(real.execute("SELECT * FROM inbreds WHERE display_name='I294213'").fetchone())
    value, basis = maturity.best(line)
    assert round(value) == 111 and basis.startswith("Estimated from") and line["maturity_rm"] is None
    assert line["protection_status"] == "off-patent"


def test_the_list_is_loaded_and_a_second_run_changes_nothing(real):
    names = {r[0] for r in real.execute("SELECT display_name FROM inbreds")}
    assert {r["line"] for r in read_printed()} <= names
    copy = sqlite3.connect(":memory:")
    real.backup(copy)
    assert load(copy) == {"printed": 0, "estimated": 0}
