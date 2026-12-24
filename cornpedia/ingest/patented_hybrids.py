"""Hybrid patents, with the two parents each patent itself names.

``data/curated/patented_hybrids.csv`` holds one row per patent. The parents are the ones
in the patent's text; a seed parent that is itself a cross is written ``(A / B)``.
``added_days`` is blank for 2026 patents, so their end date is the earliest full term.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.ingest.uspto_dates import full_term
from cornpedia.names import name_key, slugify

HYBRIDS_CSV = DATA / "curated" / "patented_hybrids.csv"
CROSS = re.compile(r"\(([^/()]+) / ([^/()]+)\)")


def _lines(parent: str) -> List[str]:
    cross = CROSS.fullmatch(parent)
    return list(cross.groups()) if cross else [parent]


def read_hybrids(path: Path = HYBRIDS_CSV) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        names = _lines(row["female"]) + _lines(row["male"])
        if not row["number"].isdigit() or any(not n.strip() or set("()/") & set(n) for n in names):
            raise ValueError("unusable row: {}".format(row))
        if name_key(row["hybrid"]) in {name_key(n) for n in names}:
            raise ValueError("a hybrid cannot be its own parent: {}".format(row))
        if date.fromisoformat(row["application_date"]) >= date.fromisoformat(row["issue_date"]):
            raise ValueError("filed after issue: {}".format(row))
    return rows


def _free_slug(conn: sqlite3.Connection, name: str) -> str:
    base = slug = slugify(name)
    n = 2
    while conn.execute("SELECT 1 FROM hybrids WHERE slug=?", (slug,)).fetchone():
        slug, n = "{}-{}".format(base, n), n + 1
    return slug


def _link(conn: sqlite3.Connection, hid: int, name: str, female: List[int], male: List[int], src: int) -> None:
    conn.execute("DELETE FROM hybrid_links WHERE hybrid_id=?", (hid,))
    for mine, others in ((female, male), (male, female)):
        conn.executemany(
            "INSERT INTO hybrid_links (inbred_id, hybrid_id, hybrid_name, other_parent_id, slot, source_id) "
            "VALUES (?,?,?,?,0,?)",
            [(iid, hid, name, others[0], src) for iid in mine],
        )


def apply_hybrids(
    conn: sqlite3.Connection, catalog, source_id: int, rows: Optional[List[Dict[str, str]]] = None
) -> Dict[str, int]:
    """Add each patent to its hybrid, creating the hybrid if it is new.

    A hybrid already on file under another patent keeps that patent as its main one.
    """
    counts = {"hybrids_added": 0, "patents_added": 0}
    for row in read_hybrids() if rows is None else rows:
        if conn.execute(
            "SELECT 1 FROM protection WHERE kind='patent' AND number=? AND hybrid_id IS NOT NULL "
            "AND source_id=?", (row["number"], source_id),
        ).fetchone():
            continue
        name, org = row["hybrid"], row["assignee"] or None
        female, male = (
            [catalog.ensure(n, is_stub=1, source_id=source_id) for n in _lines(row[side])]
            for side in ("female", "male")
        )
        found = conn.execute(
            "SELECT id, patent_no FROM hybrids WHERE name_key=?", (name_key(name),)
        ).fetchone()
        if found is None:
            hid = conn.execute(
                "INSERT INTO hybrids (name, slug, name_key, assignee) VALUES (?,?,?,?)",
                (name, _free_slug(conn, name), name_key(name), org),
            ).lastrowid
            counts["hybrids_added"] += 1
        else:
            hid = found["id"]
        if found is None or found["patent_no"] in (None, "", row["number"]):
            conn.execute(
                "UPDATE hybrids SET pedigree_raw=?, female_id=?, female2_id=?, male_id=?, male2_id=?, "
                "female_name=?, male_name=?, patent_no=?, application_date=?, issue_date=?, expiration_date=NULL, "
                "source_kind='patent_hybrid' WHERE id=?",
                (
                    "{} / {}".format(row["female"], row["male"]),
                    female[0], female[1] if len(female) > 1 else None,
                    male[0], male[1] if len(male) > 1 else None,
                    _lines(row["female"])[0], _lines(row["male"])[0],
                    row["number"], row["application_date"], row["issue_date"], hid,
                ),
            )
            _link(conn, hid, name, female, male, source_id)
        conn.execute(
            "DELETE FROM protection WHERE kind='patent' AND number=? AND hybrid_id=?", (row["number"], hid)
        )
        conn.execute(
            "INSERT INTO protection (hybrid_id, kind, number, assignee, application_date, issue_date, "
            "term_expiration_date, source_id, is_active) VALUES (?,'patent',?,?,?,?,?,?,?)",
            (
                hid, row["number"], org, row["application_date"], row["issue_date"],
                full_term(row["application_date"], row["added_days"]), source_id, 1,
            ),
        )
        counts["patents_added"] += 1
    return counts
