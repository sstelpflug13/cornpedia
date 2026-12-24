import csv
import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.ingest import recent_grants as rg

ROW = {"number": "12000001", "inbred": "PH0001", "issue_date": "2024-06-04",
       "issue_date_basis": "published", "application_date": "2022-01-03", "assignee": "Pioneer"}


def _write(path, **changes):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, ROW)
        w.writeheader()
        w.writerow({**ROW, **changes})
    return path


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


def test_curated_list_is_valid_and_dates_rise_with_the_number():
    rows = rg.read_grants()
    assert len({(r["number"], r["inbred"]) for r in rows}) == len(rows)
    dates = [r["issue_date"] for r in sorted(rows, key=lambda r: int(r["number"])) if r["issue_date"]]
    assert dates == sorted(dates)
    assert {r["issue_date_basis"] for r in rows if r["issue_date"]} == {"published", "number"}
    assert not any(r["issue_date_basis"] for r in rows if not r["issue_date"])


@pytest.mark.parametrize("bad", [
    {"issue_date": "2024-06-05"},          # a Wednesday
    {"application_date": "2025-01-01"},    # filed after issue
    {"number": "US12000001B2"},
])
def test_impossible_rows_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        rg.read_grants(_write(tmp_path / "g.csv", **bad))


def test_blank_issue_date_is_allowed(tmp_path):
    (row,) = rg.read_grants(_write(tmp_path / "g.csv", issue_date="", issue_date_basis=""))
    assert row["issue_date"] == ""


def test_shipped_database_already_holds_the_list(db):
    counts = rg.apply_grants(db, catalog=None, source_id=1)
    assert counts == {"lines_added": 0, "patents_added": 0, "dates_filled": 0}


def test_a_missing_patent_is_added_once_and_filed_dates_are_kept(db):
    first = rg.read_grants()[0]
    db.execute("DELETE FROM protection WHERE number=? AND kind='patent'", (first["number"],))
    row = {**first, "issue_date": "2024-06-04", "application_date": "2022-01-03"}
    assert rg.apply_grants(db, None, 1, [row])["patents_added"] == 1
    later = {**row, "issue_date": "2024-06-11"}
    assert rg.apply_grants(db, None, 1, [later]) == {
        "lines_added": 0, "patents_added": 0, "dates_filled": 0}
    got = db.execute("SELECT issue_date, term_expiration_date FROM protection WHERE number=?",
                     (first["number"],)).fetchone()
    assert tuple(got) == ("2024-06-04", "2042-01-03")


def test_published_pedigrees_are_on_file_and_never_overwrite(db):
    from cornpedia.ingest.published_pedigrees import add_pedigrees, read_pedigrees

    for row in read_pedigrees():
        got = db.execute("SELECT pedigree_raw FROM inbreds WHERE display_name=?", (row["line"],)).fetchone()
        assert got["pedigree_raw"] == row["pedigree"]
    assert add_pedigrees(db, None, None, 1) == 0
