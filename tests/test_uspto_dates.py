import sqlite3

from cornpedia.analysis.free_dates import last_end
from cornpedia.ingest.uspto_dates import fill_dates, full_term, mark_disclaimers, read_dates


def test_full_term_adds_the_printed_days():
    assert full_term("2016-06-02") == "2036-06-02"
    assert full_term("2016-06-02", "139") == "2036-10-19"


def test_the_curated_list_reads_and_has_no_repeats():
    numbers = [row["number"] for row in read_dates()]
    assert numbers and len(numbers) == len(set(numbers))


def test_dates_on_file_are_kept():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE protection (kind, number, application_date, issue_date, term_expiration_date)"
    )
    conn.execute("INSERT INTO protection VALUES ('patent','1','2001-01-01',NULL,NULL)")
    row = {"number": "1", "application_date": "2002-01-01", "issue_date": "2004-01-06", "added_days": "10"}
    assert fill_dates(conn, [row]) == 1
    assert conn.execute("SELECT application_date, issue_date FROM protection").fetchone() == (
        "2001-01-01", "2004-01-06",
    )
    assert fill_dates(conn, [row]) == 0


def test_a_plain_twenty_year_term_gains_the_added_days():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE protection (kind, number, application_date, issue_date, term_expiration_date)"
    )
    conn.execute("INSERT INTO protection VALUES ('patent','1','2002-01-01','2004-01-06','2022-01-01')")
    row = {"number": "1", "application_date": "2002-01-01", "issue_date": "2004-01-06", "added_days": "10"}
    assert fill_dates(conn, [row]) == 1
    assert conn.execute("SELECT term_expiration_date FROM protection").fetchone()[0] == "2022-01-11"


def test_a_disclaimer_is_marked_once():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE protection (kind, number, terminal_disclaimer DEFAULT 0)")
    conn.execute("INSERT INTO protection (kind, number) VALUES ('patent','1')")
    assert mark_disclaimers(conn, ["1", "2"]) == 1
    assert mark_disclaimers(conn, ["1", "2"]) == 0


def test_a_line_is_protected_until_its_added_days_run_out():
    patent = {"kind": "patent", "abandoned": 0, "application_date": "2006-01-01",
              "expiration_date": None, "term_expiration_date": "2027-02-05"}
    assert last_end([patent])[0].isoformat() == "2027-02-05"
