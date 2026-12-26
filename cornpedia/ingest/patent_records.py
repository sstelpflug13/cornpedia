"""Seed deposit numbers and inventors printed on inbred patents.

``data/curated/patent_records.csv`` holds patents read from the patent office's own page
images: every inbred patent the seed workbook lacked, and those whose entry in it looked
wrong. ``inbred`` is filled only where one patent covers several lines with their own
deposits. A blank field leaves what is on file. "none" in ``accession_no`` means the patent
names the line but gives it no deposit of its own.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.names import name_key
from cornpedia.patent_facts import SPLIT, inventor_names, tidy_accession

NONE = "none"
RECORDS_CSV = DATA / "curated" / "patent_records.csv"


def read_records(path: Path = RECORDS_CSV) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if not row["number"].isdigit() or (
                row["accession_no"] not in ("", NONE) and tidy_accession(row["accession_no"]) != row["accession_no"]):
            raise ValueError("unusable row: {}".format(row))
    return rows


def fill_records(conn: sqlite3.Connection, rows: Optional[List[Dict[str, str]]] = None) -> int:
    """Write the curated values, then give every record one spelling. A second run changes nothing."""
    before = conn.total_changes
    for row in read_records() if rows is None else rows:
        for column in ("accession_no", "inventors"):
            value = row[column]
            if not value:
                continue
            sql = "UPDATE protection SET {0}=? WHERE kind='patent' AND inbred_id IS NOT NULL AND number=? AND {0} IS NOT ?".format(column)
            value = None if value == NONE else value
            args = [value, row["number"], value]
            if row["inbred"]:
                sql += " AND inbred_id=(SELECT id FROM inbreds WHERE canonical_name=?)"
                args.append(name_key(row["inbred"]))
            conn.execute(sql, args)
    for pid, accession, inventors in conn.execute(
        "SELECT id, accession_no, inventors FROM protection WHERE kind='patent' "
        "AND (accession_no IS NOT NULL OR inventors IS NOT NULL)"
    ).fetchall():
        tidy = (tidy_accession(accession), SPLIT.join(inventor_names(inventors)) or None)
        if tidy != (accession, inventors):
            conn.execute("UPDATE protection SET accession_no=?, inventors=? WHERE id=?", (*tidy, pid))
    return conn.total_changes - before
