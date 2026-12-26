"""Make every line's patented progeny and patented hybrids right, then refresh every total.

    python scripts/fix_line_counts.py [path/to/cornpedia.sqlite]

Joins records that are one line under two names, corrects parents the patents contradict,
fills parents that were blank, and lists each hybrid once per parent. Safe to run again.
Run ``scripts/ingest_hybrid_trials.py`` afterwards: combining ability and estimated maturities use the parents.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.ingest.build import (
    compute_founder_contrib,
    compute_historical_complement,
    compute_status_and_metrics,
)
from cornpedia.ingest.line_counts import (
    correct_pedigrees,
    merge_same_lines,
    rebuild_hybrid_links,
    refile_hybrid_certificates,
    remove_unused_stubs,
    set_hybrid_parents,
)
from cornpedia.ingest.pool import impute_from_kinship
from cornpedia.ingest.published_pedigrees import add_pedigrees
from scripts.ingest_recent_patents import attach_pedigree, load_catalog, source_id


def main() -> None:
    conn = connect(Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH)
    src = source_id(conn)
    done = {"certificates_refiled": refile_hybrid_certificates(conn), "lines_joined": merge_same_lines(conn)}
    catalog = load_catalog(conn)
    done["pedigrees_corrected"] = correct_pedigrees(conn, catalog, attach_pedigree, src)
    done["pedigrees_added"] = add_pedigrees(conn, catalog, attach_pedigree, src)
    done["hybrid_parents_set"] = set_hybrid_parents(conn, catalog, src)
    done["hybrid_links"] = rebuild_hybrid_links(conn)
    done["unused_names_removed"] = remove_unused_stubs(conn)
    compute_status_and_metrics(conn)
    compute_founder_contrib(conn)
    compute_historical_complement(conn)
    impute_from_kinship(conn)
    conn.execute("UPDATE inbreds SET pool='unknown' WHERE pool IS NULL")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print(done)


if __name__ == "__main__":
    main()
