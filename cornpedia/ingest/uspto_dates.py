"""Patent dates from the USPTO bulk tables (g_patent, g_application, g_us_term_of_grant).

``data/curated/uspto_dates.csv`` holds one row per patent. ``added_days`` is the patent
term adjustment printed on the patent, blank when there is none. The end date worked out
here is only a first value: 20 years from filing plus those days. ``patent_terms`` runs
next and allows for an earlier application, a disclaimer and patents filed before 1995.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.status import add_years

DATES_CSV = DATA / "curated" / "uspto_dates.csv"
DISCLAIMERS_CSV = DATA / "curated" / "terminal_disclaimers.csv"
SOURCE_URL = "https://data.uspto.gov/bulkdata/datasets/pvgpatdis"


def read_dates(path: Path = DATES_CSV) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        filed, issued = (date.fromisoformat(row[k]) for k in ("application_date", "issue_date"))
        if not row["number"].isdigit() or filed >= issued:
            raise ValueError("unusable row: {}".format(row))
    return rows


def read_disclaimers(path: Path = DISCLAIMERS_CSV) -> List[str]:
    """Patents whose owner gave up part of the term. The tables do not say how much."""
    with open(path, newline="", encoding="utf-8") as handle:
        return [row["number"] for row in csv.DictReader(handle)]


def mark_disclaimers(conn: sqlite3.Connection, numbers: Optional[List[str]] = None) -> int:
    before = conn.total_changes
    conn.executemany(
        "UPDATE protection SET terminal_disclaimer=1 "
        "WHERE kind='patent' AND number=? AND terminal_disclaimer=0",
        [(n,) for n in (read_disclaimers() if numbers is None else numbers)],
    )
    return conn.total_changes - before


def full_term(filed: str, added_days: str = "") -> str:
    end = add_years(date.fromisoformat(filed), 20)
    return (end + timedelta(days=int(added_days or 0))).isoformat()


def fill_dates(conn: sqlite3.Connection, rows: Optional[List[Dict[str, str]]] = None) -> int:
    """Fill blank dates by patent number, and add the USPTO's extra days to a plain 20-year term.

    Any other date already on file is kept.
    """
    before = conn.total_changes
    for row in read_dates() if rows is None else rows:
        filed, issued = row["application_date"], row["issue_date"]
        plain, full = full_term(filed), full_term(filed, row["added_days"])
        if full != plain:
            conn.execute(
                "UPDATE protection SET term_expiration_date=? "
                "WHERE kind='patent' AND number=? AND term_expiration_date=?",
                (full, row["number"], plain),
            )
        conn.execute(
            "UPDATE protection SET application_date=COALESCE(application_date,?), "
            "issue_date=COALESCE(issue_date,?), term_expiration_date=COALESCE(term_expiration_date,?) "
            "WHERE kind='patent' AND number=? AND (application_date IS NULL OR issue_date IS NULL "
            "OR term_expiration_date IS NULL)",
            (filed, issued, full, row["number"]),
        )
    return conn.total_changes - before
