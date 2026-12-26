import re
import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.ingest.patent_records import fill_records, read_records
from cornpedia.patent_facts import facts_html, facts_of, inventor_names, summary, tidy_accession


@pytest.fixture(scope="module")
def conn():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    c = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    yield c
    c.close()


@pytest.mark.parametrize("raw, tidy", [
    ("PTA- 3129", "PTA-3129"), ("PTA-l2496", "PTA-12496"), ("PTA12493", "PTA-12493"), ("PTA-6947****", "PTA-6947"),
    ("209657", "ATCC 209657"), ("ATCC 10742", "PTA-10742"), ("Acc-10883", "PTA-10883"), ("NCIMB No. 41375", "NCIMB 41375"), ("202005028", "NCMA 202005028"), ("", None), (None, None),
])
def test_one_spelling_per_deposit(raw, tidy):
    assert tidy_accession(raw) == tidy and tidy_accession(tidy) == tidy


def test_inventors_read_first_name_first():
    assert inventor_names("Meis; Shane - Carlone, Jr.; Mario Rosario - . - et.al.") == ["Shane Meis", "Mario Rosario Carlone, Jr."]
    assert inventor_names("Lora Lynn Kilgore-Norquest; Jon Popi") == ["Lora Lynn Kilgore-Norquest", "Jon Popi"]
    assert inventor_names(". - . - . - .") == inventor_names(None) == []


def _small():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inbreds (id, canonical_name)")
    conn.executemany("INSERT INTO inbreds VALUES (?,?)", [(1, "AA1"), (2, "BB2")])
    conn.execute("CREATE TABLE protection (id INTEGER PRIMARY KEY, inbred_id, kind, number, accession_no, inventors, "
                 "issue_date, expiration_date, term_expiration_date, terminal_disclaimer DEFAULT 0)")
    conn.executemany("INSERT INTO protection (inbred_id, kind, number, accession_no, inventors, issue_date, "
                     "expiration_date, term_expiration_date) VALUES (?,'patent',?,?,?,?,?,?)", [
                         (1, "7", "PTA-9", "Popi; Jon - . - . - .", "2005-01-04", "2013-01-04", "2022-05-01"),
                         (2, "7", "PTA-9", None, "2005-01-04", None, "2022-05-01"),
                         (1, "8", None, "Popi; Jon - Meis; Shane - . - .", "2009-01-06", None, "2027-05-01"),
                         (1, "8", None, "Popi; Jon - Meis; Shane - . - .", "2009-01-06", None, "2027-05-01")])
    return conn


def test_a_shared_patent_gives_each_line_its_own_deposit_and_a_rerun_changes_nothing():
    conn = _small()
    rows = [{"number": "7", "inbred": "aa1", "accession_no": "PTA-1234", "inventors": ""},
            {"number": "7", "inbred": "BB2", "accession_no": "none", "inventors": "Jon Popi"}]
    assert fill_records(conn, rows)
    assert conn.execute("SELECT accession_no, inventors FROM protection WHERE number='7' ORDER BY id").fetchall() == [
        ("PTA-1234", "Jon Popi"), (None, "Jon Popi")]
    assert fill_records(conn, rows) == 0


def test_a_line_with_two_patents():
    found = facts_of(_small(), [1])[1]
    assert [p["number"] for p in found] == ["7", "8"]
    assert found[0]["expires"] == "2013-01-04" and found[0]["full_term"] == "2022-05-01"
    assert summary(found) == {"accession": "PTA-9", "patent_issued": "2005-01-04", "patent_expires": "2027-05-01",
                              "inventors": "Jon Popi; Shane Meis"}
    page = facts_html(found)
    assert "full term 2022-05-01" in page and "Not on file" in page and "Jon Popi, Shane Meis" in page
    assert facts_html([]) == ""


def test_the_curated_list_reads_and_has_no_repeats():
    keys = [(r["number"], r["inbred"]) for r in read_records()]
    assert keys and len(keys) == len(set(keys))


def test_the_shipped_database_is_up_to_date(conn):
    copy = sqlite3.connect(":memory:")
    conn.backup(copy)
    assert fill_records(copy) == 0


def test_every_patented_line_has_its_details(conn):
    rows = conn.execute("SELECT number, accession_no, inventors, issue_date, term_expiration_date FROM protection "
                        "WHERE kind='patent' AND inbred_id IS NOT NULL").fetchall()
    assert all(r[2] and r[3] and r[4] for r in rows)
    assert all(re.fullmatch(r"PTA-\d{3,6}|ATCC \d{5,6}|NCMA 20\d{7}|NCIMB \d{5}", r[1]) for r in rows if r[1])
    # These cover several lines and deposit one or none of them, or print a blank where the number belongs.
    several = {"4705910", "6372969", "8502024", "9867344", "11412681", "11712011"}
    unfilled = {"6849790", "7368641", "7453030", "7456342", "9258959", "9371542", "12419251"}
    assert {r[0] for r in rows if not r[1]} == several | unfilled


def test_lines_share_a_deposit_only_where_their_patents_print_it(conn):
    shared = {r[0] for r in conn.execute(
        "SELECT accession_no FROM protection WHERE kind='patent' AND accession_no IS NOT NULL "
        "AND inbred_id IS NOT NULL GROUP BY 1 HAVING COUNT(DISTINCT inbred_id) > 1")}
    assert shared == {"PTA-3224", "PTA-7993", "PTA-8880", "PTA-12000", "PTA-123549", "PTA-124385", "PTA-124407", "PTA-127501",
                      "NCMA 202504025"}
