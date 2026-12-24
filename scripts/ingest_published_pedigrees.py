"""Fill blank pedigrees from ``data/curated/published_pedigrees.csv``.

    python scripts/ingest_published_pedigrees.py [path/to/cornpedia.sqlite]

Safe to run again: a second run changes nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.ingest.build import compute_founder_contrib, compute_status_and_metrics
from cornpedia.ingest.pool import impute_from_kinship
from cornpedia.ingest.published_pedigrees import add_pedigrees
from scripts.ingest_recent_patents import attach_pedigree, load_catalog, source_id


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    added = add_pedigrees(conn, load_catalog(conn), attach_pedigree, source_id(conn))
    compute_status_and_metrics(conn)
    compute_founder_contrib(conn)
    impute_from_kinship(conn)
    conn.execute("UPDATE inbreds SET pool='unknown' WHERE pool IS NULL")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print("pedigrees added:", added)


if __name__ == "__main__":
    main()
