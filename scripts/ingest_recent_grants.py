"""Add the curated patent list to an existing database and refresh every status.

    python scripts/ingest_recent_grants.py [path/to/cornpedia.sqlite]

Safe to run again: a second run changes nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import AS_OF, DB_PATH
from cornpedia.db import connect, set_meta
from cornpedia.ingest.build import compute_status_and_metrics
from cornpedia.ingest.recent_grants import apply_grants, tidy
from scripts.ingest_recent_patents import load_catalog, source_id


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    counts = apply_grants(conn, load_catalog(conn), source_id(conn))
    counts["records_tidied"] = tidy(conn)
    compute_status_and_metrics(conn)
    set_meta(conn, "as_of", AS_OF.isoformat())
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print(counts)


if __name__ == "__main__":
    main()
