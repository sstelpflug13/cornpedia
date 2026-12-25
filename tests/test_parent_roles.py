import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.parent_roles import VERDICTS, infer_roles


@pytest.fixture
def db():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def roles(db, name):
    return infer_roles(db, db.execute("SELECT id FROM hybrids WHERE name=?", (name,)).fetchone()[0])


def test_p1197_has_all_three_signs(db):
    r = roles(db, "X08D492")
    assert (r["female"], r["male"], r["verdict"], r["reasons"]) == ("PH1V69", "PH1V5T", "agree", [])
    assert r["second"] == {"first": 0, "second": 28}  # its other hybrids, not this one


def test_conflicting_signs_give_no_side(db):
    r = roles(db, "X90C510")
    assert r["verdict"] == "conflict" and r["female"] is None and r["male"] is None
    assert any("PHWPD is written first in 1 and second in 7" in reason for reason in r["reasons"])


def test_weak_and_missing_evidence_is_named(db):
    assert roles(db, "31G98")["verdict"] == "order only"
    assert roles(db, "X00M480")["verdict"] == "partial"
    assert roles(db, "3860")["verdict"] == "missing" and roles(db, "3489")["verdict"] == "missing"
    assert infer_roles(db, -1)["verdict"] == "missing"


def test_every_hybrid_gets_a_known_verdict(db):
    ids = [r[0] for r in db.execute("SELECT id FROM hybrids")]
    results = [infer_roles(db, i) for i in ids[::25]]
    assert all(r["verdict"] in VERDICTS for r in results)
    assert all((r["female"] is None) == (r["verdict"] in ("conflict", "missing")) for r in results)
