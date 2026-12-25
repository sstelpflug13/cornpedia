#!/usr/bin/env python3
"""Load the hybrid trial results printed in patents, and rank the hybrids they connect.

    python scripts/ingest_hybrid_trials.py

data/curated/hybrid_trials.csv (made by scripts/read_hybrid_trials.py) has one
line per hybrid in a printed comparison. Both tables are built anew each time.
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.hybrid_ranking import Seen, rank  # noqa: E402
from cornpedia.ingest.trial_rows import FIELDS, TRAITS, family  # noqa: E402

CSV_PATH = ROOT / "data" / "curated" / "hybrid_trials.csv"
# Limagrain's long trait-version names are misread too often to say which rows are one hybrid; the others print too few.
RANKED = ("Pioneer", "Bayer", "Mycogen")


def load(conn: sqlite3.Connection, rows: Iterable[dict]) -> str:
    rows = list(rows)
    conn.execute("DROP TABLE IF EXISTS hybrid_trials")
    conn.execute("DROP TABLE IF EXISTS hybrid_ranks")
    conn.execute("CREATE TABLE hybrid_trials (id INTEGER PRIMARY KEY, {}, {}, family TEXT, hybrid_id INTEGER REFERENCES hybrids(id))".format(
        ", ".join(f"{f} {'INTEGER' if f in ('own', 'named', 'locations') else 'TEXT'}" for f in FIELDS[:8]),
        ", ".join(f"{t} REAL" for t in TRAITS)))
    conn.execute("CREATE TABLE hybrid_ranks (family TEXT, trait TEXT, grp INTEGER, hybrid TEXT, hybrid_id INTEGER REFERENCES hybrids(id), "
                 "estimate REAL, error REAL, comparisons INTEGER, rank INTEGER, of INTEGER, "
                 "PRIMARY KEY (hybrid, family, trait)) WITHOUT ROWID")
    company = {n: family(c) for n, c in conn.execute("SELECT patent_no, coalesce(origin, assignee) FROM hybrids WHERE patent_no IS NOT NULL")}
    lines = {n: family(c) for n, c in conn.execute(
        "SELECT replace(replace(p.number, ',', ''), 'US', ''), coalesce(i.germplasm_origin, p.assignee) FROM protection p "
        "JOIN inbreds i ON i.id = p.inbred_id WHERE p.kind LIKE '%patent%' AND p.number IS NOT NULL")}
    ids = {name: i for i, name in conn.execute("SELECT id, name FROM hybrids")}
    parents = defaultdict(set)
    for name, *pair in conn.execute("SELECT name, female_name, male_name FROM hybrids"):
        parents[frozenset(pair)].add(name)
    seen = defaultdict(list)
    marks = ", ".join("?" * (len(FIELDS) + 2))
    for r in rows:
        if " x " in r["hybrid"]:  # a cross printed by its parents, and sold under one name
            sold = parents.get(frozenset(r["hybrid"].split(" x ")), ())
            if len(sold) == 1:
                r = {**r, "hybrid": next(iter(sold))}
        group = (company if r["source"] == "hybrid patent" else lines).get(r["patent"], "?")
        conn.execute(f"INSERT INTO hybrid_trials ({', '.join(FIELDS)}, family, hybrid_id) VALUES ({marks})",
                     [r[f] if r[f] != "" else None for f in FIELDS] + [group, ids.get(r["hybrid"])])
        # "Control hybrid 1" is another hybrid in every patent, so it can link nothing. "Hybrid with PH123" is one
        # hybrid throughout its patent, so the checks it stood beside can be compared through it.
        if r["named"] == "1" or r["hybrid"].startswith("Hybrid with "):
            for trait in TRAITS:
                if r[trait] != "":
                    seen[group, trait].append(Seen((r["patent"], r["comparison"]), r["hybrid"], float(r[trait])))
    ranked = 0
    for (group, trait), found in sorted(seen.items()):
        if group not in RANKED:
            continue
        for k in rank(found):
            conn.execute("INSERT INTO hybrid_ranks VALUES (?,?,?,?,?,?,?,?,?,?)", (
                group, trait, k.group, k.hybrid, ids.get(k.hybrid), round(k.estimate, 2), round(k.error, 2), k.comparisons, k.rank, k.of))
            ranked += 1
    conn.execute("CREATE INDEX idx_trials_hybrid ON hybrid_trials(hybrid)")
    conn.execute("CREATE INDEX idx_trials_patent ON hybrid_trials(patent)")
    conn.commit()
    return f"{len(rows)} trial lines, {ranked} ranks"


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    with open(CSV_PATH, newline="") as f:
        print(load(conn, csv.DictReader(f)))
    # No trait is filed under a hybrid, so a full index over them only takes up room.
    conn.execute("DROP INDEX IF EXISTS idx_traits_hybrid")
    conn.execute("CREATE INDEX idx_traits_hybrid ON traits(hybrid_id) WHERE hybrid_id IS NOT NULL")
    conn.execute("VACUUM")
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main()
