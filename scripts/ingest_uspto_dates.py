"""Fill blank patent dates from ``data/curated/uspto_dates.csv`` and correct every patent's end date.

    python scripts/ingest_uspto_dates.py [path/to/cornpedia.sqlite]

Safe to run again: a second run changes nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect, ensure_columns
from cornpedia.ingest.build import compute_status_and_metrics
from cornpedia.ingest.patent_terms import set_terms
from cornpedia.ingest.uspto_dates import fill_dates, mark_disclaimers


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    ensure_columns(conn)
    filled = fill_dates(conn)
    disclaimed = mark_disclaimers(conn)
    corrected = set_terms(conn)
    compute_status_and_metrics(conn)
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print("patent records with dates filled:", filled, "disclaimers marked:", disclaimed,
          "end dates corrected:", corrected)


if __name__ == "__main__":
    main()
