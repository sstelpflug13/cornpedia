#!/usr/bin/env python3
"""Mark certificates whose days and heat units were not, or may not have been, counted from emergence.

    python scripts/check_day_counts.py FOLDER_OF_CERTIFICATE_TEXTS

FOLDER has one <certificate>.txt each, as read by scripts/read_pvp_certificates.py. Rewrites the
"basis" column of data/curated/pvp_traits.csv; run scripts/ingest_pvp_certificates.py afterwards.
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.ingest.day_counts import TRAITS, start_of_count  # noqa: E402

CSV_PATH = ROOT / "data" / "curated" / "pvp_traits.csv"
FAMILY = ("DeKalb", "Holden", "Asgrow", "Monsanto")


def main(texts: Path) -> None:
    with open(CSV_PATH, newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    company = dict(sqlite3.connect(DB_PATH).execute("SELECT display_name, germplasm_origin FROM inbreds"))
    counts = defaultdict(dict)
    for row in rows:
        if row["trait"] in TRAITS:
            counts[row["certificate"]][row["trait"]] = float(row["value"])
    done, basis = Counter(), {}
    for row in rows:
        if row["trait"] not in TRAITS:
            continue
        number = row["certificate"]
        if number not in basis:
            path = texts / f"{number}.txt"
            basis[number] = start_of_count(
                row["basis"], path.read_text() if path.exists() else "", counts[number], number,
                any(name in (company.get(row["line"]) or "") for name in FAMILY))
            done[basis[number]] += 1
        row["basis"] = basis[number]
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
    print(dict(done))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
