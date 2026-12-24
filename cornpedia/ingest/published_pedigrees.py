"""Parents read by hand or by OCR from a patent's own breeding history.

``data/curated/published_pedigrees.csv`` holds one row per line with the patent that
states the cross, so every pedigree added here can be checked against its source.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from typing import List, Optional

from cornpedia.config import DATA
from cornpedia.names import name_key
from cornpedia.pedigree import parse_pedigree

PEDIGREES = DATA / "curated" / "published_pedigrees.csv"


def read_pedigrees(path: Path = PEDIGREES) -> List[dict]:
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        parsed = parse_pedigree(row["pedigree"])
        if not row["patent"].isdigit() or not parsed.ok or len(parsed.parents) < 2:
            raise ValueError("unusable row: {}".format(row))
        if name_key(row["line"]) in {name_key(p.name) for p in parsed.parents}:
            raise ValueError("a line cannot be its own parent: {}".format(row))
    return rows


def add_pedigrees(
    conn: sqlite3.Connection, catalog, attach, source_id: int, rows: Optional[List[dict]] = None
) -> int:
    """Fill pedigrees that are blank. One already on file is never replaced."""
    added = 0
    for row in read_pedigrees() if rows is None else rows:
        line = conn.execute(
            "SELECT id FROM inbreds WHERE canonical_name=? AND COALESCE(pedigree_raw,'')=''",
            (name_key(row["line"]),),
        ).fetchone()
        if line:
            attach(catalog, line["id"], row["pedigree"], source_id)
            added += 1
    return added
