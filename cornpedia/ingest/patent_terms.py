"""When each patent's term ends.

The rule, checked on 2026-12-26 against Google Patents for 60 patents (58 agree to the day):

* 20 years from the earliest application for the same line, plus the days the patent office
  added to that patent. A later patent on a line continues the first application, so it
  does not get 20 years of its own.
* A patent filed before 8 June 1995 has the later of that date and 17 years from issue.
* A date up to which the owner disclaimed the term is an upper limit.

``data/curated/patent_terms.csv`` holds the added days and disclaimer dates from the USPTO's
bulk table (g_us_term_of_grant), and ``printed_end`` where Google Patents was read instead.
A blank ``added_days`` means the number is unknown.

``expiration_date`` earlier than the term is an unpaid maintenance fee and is kept.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.status import add_years, parse_date

TERMS_CSV = DATA / "curated" / "patent_terms.csv"
TWENTY_YEAR_RULE = date(1995, 6, 8)
SAME = timedelta(days=1)  # older dates on file ran one day long


def read_terms(path: Path = TERMS_CSV) -> Dict[str, Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return {row["number"]: row for row in csv.DictReader(handle)}


def term_end(row: Dict[str, str], filed: date, issued: Optional[date], first_filed: date) -> date:
    if row["printed_end"]:
        return date.fromisoformat(row["printed_end"])
    end = add_years(first_filed, 20) + timedelta(days=int(row["added_days"]))
    if filed < TWENTY_YEAR_RULE and issued:
        end = max(end, add_years(issued, 17))
    if row["disclaimed_to"]:
        end = min(end, date.fromisoformat(row["disclaimed_to"]))
    return end


def first_filings(conn: sqlite3.Connection) -> Dict[str, date]:
    """Each line patent's earliest same-line filing date, by patent number."""
    lines: Dict[int, List] = {}
    for iid, number, filed in conn.execute(
        "SELECT inbred_id, number, application_date FROM protection "
        "WHERE kind='patent' AND inbred_id IS NOT NULL AND number IS NOT NULL"
    ):
        when = parse_date(filed)
        if when:
            lines.setdefault(iid, []).append((when, number))
    out: Dict[str, date] = {}
    for patents in lines.values():
        first = min(patents)[0]
        for when, number in patents:
            out[number] = min(first, out.get(number, when))
    return out


def set_terms(conn: sqlite3.Connection, terms: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, int]:
    """Correct the end dates. A second run changes nothing."""
    terms = read_terms() if terms is None else terms
    first = first_filings(conn)
    count = {"patents": 0, "hybrids": 0}
    old_terms: Dict[str, date] = {}
    new_terms: Dict[str, date] = {}
    for pid, number, filed, issued, term, ends in conn.execute(
        "SELECT id, number, application_date, issue_date, term_expiration_date, expiration_date "
        "FROM protection WHERE kind='patent' AND number IS NOT NULL"
    ).fetchall():
        row, when = terms.get(number.lstrip("0")), parse_date(filed)
        if row is None or when is None or not (row["printed_end"] or row["added_days"]):
            continue
        new = term_end(row, when, parse_date(issued), first.get(number, when))
        old = parse_date(term)
        new_terms[number] = new
        if old:
            old_terms[number] = old
        expires = _moved(parse_date(ends), old, new)
        if new != old or expires != parse_date(ends):
            conn.execute(
                "UPDATE protection SET term_expiration_date=?, expiration_date=? WHERE id=?",
                (new.isoformat(), expires.isoformat() if expires else None, pid),
            )
            count["patents"] += 1
    for hid, number, ends in conn.execute(
        "SELECT id, patent_no, expiration_date FROM hybrids WHERE patent_no IS NOT NULL AND expiration_date IS NOT NULL"
    ).fetchall():
        have, new = parse_date(ends), new_terms.get(number)
        if new is None or have is None:
            continue
        expires = _moved(have, old_terms.get(number), new)
        if expires != have:
            conn.execute("UPDATE hybrids SET expiration_date=? WHERE id=?", (expires.isoformat(), hid))
            count["hybrids"] += 1
    return count


def _moved(ends: Optional[date], old_term: Optional[date], new_term: date) -> Optional[date]:
    """An end date that was only the term moves with it. An earlier one is a lapse and stays."""
    if ends is None:
        return None
    if ends > new_term or (old_term and abs(ends - old_term) <= SAME):
        return new_term
    return ends
