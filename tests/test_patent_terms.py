import sqlite3
from datetime import date

import pytest

from cornpedia.config import DB_PATH
from cornpedia.ingest.patent_terms import set_terms


def row(number, added="0", disclaimed="", printed=""):
    return {"number": number, "added_days": added, "disclaimed_to": disclaimed, "printed_end": printed}


@pytest.fixture
def conn():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE protection (id INTEGER PRIMARY KEY, inbred_id, hybrid_id, kind DEFAULT 'patent', number,
            application_date, issue_date, term_expiration_date, expiration_date);
        CREATE TABLE hybrids (id INTEGER PRIMARY KEY, patent_no, expiration_date);
        INSERT INTO protection (inbred_id, number, application_date, issue_date, term_expiration_date, expiration_date) VALUES
            (1, '1', '2003-03-07', '2007-01-23', '2024-01-24', '2024-01-24'),
            (1, '2', '2007-01-23', '2009-04-21', '2027-01-24', '2027-01-24'),
            (2, '3', '1994-01-10', '1997-06-03', '2014-01-11', NULL),
            (3, '4', '2002-10-31', '2006-01-24', '2022-11-01', '2014-01-24'),
            (4, '5', '1998-01-05', '2000-01-04', '2018-01-06', NULL);
        INSERT INTO protection (hybrid_id, number, application_date, issue_date, term_expiration_date)
            VALUES (7, '6', '2005-05-05', '2008-01-01', '2025-05-06');
        INSERT INTO hybrids VALUES (7, '6', '2025-05-06');
    """)
    return conn


def test_the_rule(conn):
    terms = {r["number"]: r for r in (
        row("1", "333"), row("2"), row("3"), row("4", "86"), row("5", disclaimed="2016-01-31"), row("6", "10"))}
    set_terms(conn, terms)
    ends = {n: (t, e) for n, t, e in conn.execute("SELECT number, term_expiration_date, expiration_date FROM protection")}
    assert ends["1"] == ("2024-02-03", "2024-02-03")
    assert ends["2"] == ("2023-03-07", "2023-03-07")  # continues the first application
    assert ends["3"][0] == "2014-06-03"  # filed before June 1995: 17 years from issue is later
    assert ends["4"] == ("2023-01-25", "2014-01-24")  # an unpaid fee still ends it early
    assert ends["5"][0] == "2016-01-31"
    assert conn.execute("SELECT expiration_date FROM hybrids").fetchone()[0] == "2025-05-15"
    assert set_terms(conn, terms) == {"patents": 0, "hybrids": 0}


# Read on Google Patents, 2026-12-26.
PRINTED = {
    "7521609": "2023-07-24", "7541522": "2022-05-05", "7435885": "2025-01-31", "9518269": "2033-04-04",
    "8791344": "2030-05-31", "7985902": "2027-05-14", "8450581": "2024-10-14", "7511199": "2027-01-01",
    "7514610": "2027-02-16", "7547824": "2026-12-29", "7166776": "2023-09-02", "7173171": "2024-02-02",
    "7700853": "2026-11-11", "5476999": "2012-12-19", "6188002": "2017-01-15",
}


def test_dates_on_file_match_those_printed():
    conn = sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)
    for number, printed in PRINTED.items():
        found = {date.fromisoformat(d) for d, in conn.execute(
            "SELECT term_expiration_date FROM protection WHERE number=?", (number,))}
        assert found == {date.fromisoformat(printed)}, number
    assert set_terms_on_copy(conn) == {"patents": 0, "hybrids": 0}


def set_terms_on_copy(conn):
    copy = sqlite3.connect(":memory:")
    conn.backup(copy)
    return set_terms(copy)
