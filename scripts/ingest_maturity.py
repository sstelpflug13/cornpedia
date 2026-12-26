"""Fill missing relative maturities, and estimate the rest from hybrids or parents.

    python scripts/ingest_maturity.py [path/to/cornpedia.sqlite]

Run it after anything that adds hybrids, parents or printed maturities. Safe to run again.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect, ensure_columns
from cornpedia.ingest.maturity import load


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    ensure_columns(conn)
    print("lines changed:", load(conn))
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()


if __name__ == "__main__":
    main()
