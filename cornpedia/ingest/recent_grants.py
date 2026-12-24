"""Inbred patents read from public patent lists since the seed workbook was made.

``data/curated/recent_grants.csv`` holds one row per patent and line. The lists give
numbers and dates but no parents, so this module never writes a pedigree.

``issue_date_basis`` says where the issue date came from. "published" was read from a
patent list. "number" was worked out from the patent number: numbers run in order and
each Tuesday's corn patents sit together, about 6,000 apart from the next week's.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.names import name_key
from cornpedia.status import add_years

GRANTS_CSV = DATA / "curated" / "recent_grants.csv"

# One institution or company must not be counted as two.
ORIGIN_FIXES = {
    "Iowa State Universityy": "Iowa State University",
    "University of Conneticutt": "University of Connecticut",
    "GARST": "Garst",
    "GOLDEN HARVEST": "Golden Harvest",
    "HOEGEMEYER": "Hoegemeyer",
}


def read_grants(path: Path = GRANTS_CSV) -> List[Dict[str, str]]:
    """Rows of the curated list; raises on one that cannot be a US patent grant."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        issued = date.fromisoformat(r["issue_date"]) if r["issue_date"] else None
        filed = date.fromisoformat(r["application_date"]) if r["application_date"] else None
        if not r["number"].isdigit() or not name_key(r["inbred"]):
            raise ValueError("bad patent number or name: {}".format(r))
        if issued and issued.weekday() != 1:
            raise ValueError("US patents issue on Tuesdays: {}".format(r))
        if filed and issued and filed >= issued:
            raise ValueError("filed after issue: {}".format(r))
    return rows


def _nominal_term(filed: Optional[str]) -> Optional[str]:
    return add_years(date.fromisoformat(filed), 20).isoformat() if filed else None


def _find(conn: sqlite3.Connection, name: str) -> Optional[int]:
    key = name_key(name)
    row = conn.execute("SELECT id FROM inbreds WHERE canonical_name=?", (key,)).fetchone()
    if row is None:
        row = conn.execute("SELECT inbred_id FROM aliases WHERE alias_key=?", (key,)).fetchone()
    return int(row[0]) if row else None


def apply_grants(conn: sqlite3.Connection, catalog, source_id: int, rows=None) -> Dict[str, int]:
    """Add missing patents and fill missing dates. Dates already on file are kept."""
    counts = {"lines_added": 0, "patents_added": 0, "dates_filled": 0}
    for r in read_grants() if rows is None else rows:
        filed = r["application_date"] or None
        term = _nominal_term(filed)
        iid = _find(conn, r["inbred"])
        if iid is None:
            iid = catalog.ensure(
                r["inbred"], origin=r["assignee"] or None, is_stub=0, source_id=source_id,
                notes="Added from US{}.".format(r["number"]),
            )
            counts["lines_added"] += 1
        have = conn.execute(
            "SELECT id, issue_date, application_date, term_expiration_date FROM protection "
            "WHERE kind='patent' AND number=? AND inbred_id=?",
            (r["number"], iid),
        ).fetchone()
        if have is None:
            conn.execute(
                "INSERT INTO protection (inbred_id, kind, number, assignee, application_date, "
                "issue_date, term_expiration_date, source_id, is_active) "
                "VALUES (?,'patent',?,?,?,?,?,?,1)",
                (iid, r["number"], r["assignee"] or None, filed, r["issue_date"] or None, term, source_id),
            )
            conn.execute("UPDATE inbreds SET is_stub=0 WHERE id=?", (iid,))
            counts["patents_added"] += 1
            continue
        fill = {
            "issue_date": None if have[1] else r["issue_date"] or None,
            "application_date": None if have[2] else filed,
            "term_expiration_date": None if have[3] else term,
        }
        fill = {k: v for k, v in fill.items() if v}
        if fill:
            conn.execute(
                "UPDATE protection SET {} WHERE id=?".format(", ".join(k + "=?" for k in fill)),
                (*fill.values(), have[0]),
            )
            counts["dates_filled"] += 1
    return counts


def tidy(conn: sqlite3.Connection) -> int:
    """Spelling of origins, and pedigree edges that make a line its own parent."""
    n = 0
    for wrong, right in ORIGIN_FIXES.items():
        n += conn.execute(
            "UPDATE inbreds SET germplasm_origin=? WHERE germplasm_origin=?", (right, wrong)
        ).rowcount
    n += conn.execute("DELETE FROM pedigree_edges WHERE child_id=parent_id").rowcount
    return n


