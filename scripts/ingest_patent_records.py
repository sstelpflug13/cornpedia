"""Load seed deposit numbers and inventors from ``data/curated/patent_records.csv``.

    python scripts/ingest_patent_records.py [path/to/cornpedia.sqlite]

Safe to run again: a second run changes nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.ingest.patent_records import fill_records


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    print("patent records changed:", fill_records(conn))
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()


if __name__ == "__main__":
    main()
