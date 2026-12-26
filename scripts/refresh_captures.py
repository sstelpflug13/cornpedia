"""Apply the curated hybrid parents to an existing database without a rebuild.

Use after editing ``CAPTURE_EDGES`` when the seed workbook is not at hand:

    python scripts/refresh_captures.py [path/to/cornpedia.sqlite]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.ingest.build import compute_founder_contrib, compute_status_and_metrics
from cornpedia.ingest.captures import refresh_hybrid_parents, rematch_pioneer_selections
from cornpedia.ingest.pool import impute_from_kinship


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    source = conn.execute("SELECT id FROM sources WHERE code='industry_captures'").fetchone()
    changed = refresh_hybrid_parents(conn, source["id"] if source else None)
    changed += rematch_pioneer_selections(conn, source["id"] if source else None)
    compute_status_and_metrics(conn)
    compute_founder_contrib(conn)
    impute_from_kinship(conn)
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print("curated edges changed:", changed)


if __name__ == "__main__":
    main()
