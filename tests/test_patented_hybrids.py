import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.ingest.patented_hybrids import apply_hybrids, read_hybrids
from cornpedia.queries import get_hybrid

ROW = {"number": "12999999", "hybrid": "X00T001", "female": "(PHG29 / PHG47)", "male": "PHP02",
       "issue_date": "2024-06-04", "application_date": "2022-01-03", "added_days": "10",
       "assignee": "Pioneer / Corteva"}


@pytest.fixture
def db():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    disk = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    conn = sqlite3.connect(":memory:")
    disk.backup(conn)
    disk.close()
    conn.row_factory = sqlite3.Row
    return conn


class Known:
    def __init__(self, conn):
        self.conn = conn

    def ensure(self, name, **_):
        return self.conn.execute("SELECT id FROM inbreds WHERE canonical_name=?", (name,)).fetchone()[0]


def test_curated_hybrids_are_valid_and_on_file(db):
    rows = read_hybrids()
    assert len({r["number"] for r in rows}) == len(rows)
    source = db.execute("SELECT id FROM sources WHERE code='uspto_recent'").fetchone()[0]
    assert apply_hybrids(db, None, source) == {"hybrids_added": 0, "patents_added": 0}


def test_a_hybrid_with_a_crossed_seed_parent_links_all_three_lines(db):
    assert apply_hybrids(db, Known(db), 12, [ROW]) == {"hybrids_added": 1, "patents_added": 1}
    rec = get_hybrid(db, "x00t001")
    assert rec["pedigree_raw"] == "(PHG29 / PHG47) / PHP02"
    assert rec["term_ends"] == "2042-01-13"
    links = db.execute("SELECT COUNT(*) FROM hybrid_links WHERE hybrid_id=?", (rec["id"],)).fetchone()[0]
    assert links == 3
    assert apply_hybrids(db, Known(db), 12, [ROW])["patents_added"] == 0


def test_a_second_patent_does_not_replace_the_first(db):
    apply_hybrids(db, Known(db), 12, [ROW])
    apply_hybrids(db, Known(db), 12, [{**ROW, "number": "12999998", "male": "PHG84"}])
    rec = get_hybrid(db, "x00t001")
    assert (rec["patent_no"], rec["male_name"]) == ("12999999", "PHP02")
