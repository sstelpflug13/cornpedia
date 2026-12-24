"""Add the hybrid patents in ``data/curated/patented_hybrids.csv`` and refresh every total.

    python scripts/ingest_patented_hybrids.py [path/to/cornpedia.sqlite]

Safe to run again: a second run changes nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.ingest.build import compute_status_and_metrics
from cornpedia.ingest.patented_hybrids import apply_hybrids
from scripts.ingest_recent_patents import load_catalog, source_id


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    counts = apply_hybrids(conn, load_catalog(conn), source_id(conn))
    conn.execute("UPDATE inbreds SET pool='unknown' WHERE pool IS NULL")
    compute_status_and_metrics(conn)
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print(counts)


if __name__ == "__main__":
    main()
