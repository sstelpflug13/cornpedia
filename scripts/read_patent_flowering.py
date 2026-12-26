#!/usr/bin/env python3
"""Add the days and heat units to flowering that inbred patents print to data/curated/patent_traits.csv.

    python scripts/read_patent_flowering.py FOLDER [FOLDER ...]

Each FOLDER holds page readings of patents: one folder of texts per patent (as for
scripts/read_patent_tables.py) or one <patent>.json.gz with the words of each page. Only traits that
a line has from no patent yet are added, so it is safe to run again. Run
scripts/ingest_patent_tables.py afterwards.
"""

from __future__ import annotations

import csv
import gzip
import json
import sqlite3
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH  # noqa: E402
from cornpedia.ingest.marks import FROM_PLANTING, START_UNCLEAR  # noqa: E402
from cornpedia.ingest.patent_flowering import agreed, start_unclear  # noqa: E402
from scripts.ingest_patent_tables import CSV_PATH, FIELDS, TRAITS  # noqa: E402


def readings(path: Path) -> tuple:
    """(lines of the full pages, lines of the half pages) of one patent."""
    lines = {"W": [], "L": [], "R": []}
    if path.is_dir():
        for text in sorted(path.glob("*.txt")):
            way = text.stem.lstrip("0123456789")[:1]
            if way in lines:
                lines[way] += text.read_text(errors="replace").splitlines()
    else:
        with gzip.open(path) as f:
            doc = json.load(f)
        for way, found in lines.items():
            for page in doc.get(way, {}).values():
                found += [row if isinstance(row, str) else " ".join(word[4] for word in row) for row in page]
    return lines["W"], lines["L"] + lines["R"]


def read_one(path: Path) -> tuple:
    return path.name.split(".")[0], agreed(*readings(path))


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    lines = defaultdict(set)
    for number, name in conn.execute(
        """SELECT p.number, i.display_name FROM protection p JOIN inbreds i ON i.id = p.inbred_id
           WHERE p.kind = 'patent' AND i.is_stub = 0"""):
        lines["".join(c for c in number or "" if c.isdigit())].add(name)
    with open(CSV_PATH, newline="") as f:
        rows = list(csv.DictReader(f))
    have = {(r["line"], r["trait"]) for r in rows}
    have |= set(conn.execute(
        """SELECT i.display_name, t.trait_code FROM traits t JOIN inbreds i ON i.id = t.inbred_id
           WHERE t.source_kind = 'utility_patent' AND t.value_num IS NOT NULL"""))
    # a patent on several lines has one such table for each, which this cannot tell apart
    paths = [p for folder in sys.argv[1:] for p in sorted(Path(folder).iterdir()) if len(lines[p.name.split(".")[0]]) == 1]
    added = 0
    with Pool() as pool:
        for number, values in pool.imap(read_one, paths, 8):
            unclear = start_unclear(values)
            for code, (value, start) in sorted(values.items()):
                line = next(iter(lines[number]))
                if (line, code) in have:
                    continue
                have.add((line, code))
                mark = FROM_PLANTING if start == "from planting" else START_UNCLEAR if unclear else ""
                rows.append(dict(zip(FIELDS, (number, line, code, "%g" % value, mark, "", "%s %g, counted %s" % (
                    TRAITS[code][0], value, start) + (", but at the rate of a count from planting" if unclear and not mark == FROM_PLANTING else "")))))
                added += 1
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(added, "values added from", len(paths), "patents")


if __name__ == "__main__":
    main()
