#!/usr/bin/env python3
"""Turn page texts of utility patents into data/curated/patent_traits.csv.

FOLDER holds one folder per patent number, with the text of its table pages read
several times over: 04L.txt and 04R.txt (page 4 by halves), 04W.txt (whole page),
and the same with a 2 for a second reading. A value goes in the list only when
two readings agree or the table's own arithmetic confirms it; the rest is
printed, to be settled by looking at the page.

    python scripts/read_patent_tables.py FOLDER
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH  # noqa: E402
from cornpedia.ingest.patent_tables import agreed  # noqa: E402
from scripts.ingest_patent_tables import CSV_PATH, FIELDS  # noqa: E402


def readings(folder: Path) -> tuple:
    """The texts of one patent's readings, and how each was made."""
    texts = defaultdict(str)
    for path in sorted(folder.glob("*.txt")):
        way = "whole" if "W" in path.stem else "halves"
        texts[way, path.stem.endswith("2") and len(path.stem) == 4] += "\n" + path.read_text()
    keys = sorted(texts)
    return [texts[key] for key in keys], [way for way, _ in keys]


def read_one(job: tuple) -> tuple:
    folder, number, name = job
    texts, ways = readings(folder / number)
    return (number, name, *(agreed(texts, name, ways) if texts else ([], {})))


def main() -> None:
    folder = Path(sys.argv[1])
    conn = sqlite3.connect(DB_PATH)
    lines = defaultdict(set)
    for number, name in conn.execute(
        """SELECT p.number, i.display_name FROM protection p JOIN inbreds i ON i.id = p.inbred_id
           WHERE p.kind = 'patent' AND i.is_stub = 0"""
    ):
        lines["".join(c for c in number if c.isdigit())].add(name)
    # One table for several lines cannot be told apart safely: those are read by eye.
    jobs = [(folder, p.name, next(iter(lines[p.name]))) for p in sorted(folder.iterdir())
            if p.is_dir() and len(lines[p.name]) == 1]
    with Pool() as pool, open(CSV_PATH, "w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(FIELDS)
        for number, name, kept, left_out in pool.imap(read_one, jobs, 4):
            for r in kept:
                writer.writerow([number, name, r.code, "%g" % r.value, r.environment, r.comparator, r.excerpt])
            if left_out:
                print(number, name, left_out)


if __name__ == "__main__":
    main()
