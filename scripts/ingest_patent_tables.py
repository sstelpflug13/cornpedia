#!/usr/bin/env python3
"""Load the trait values read from the tables of recent utility patents.

    python scripts/ingest_patent_tables.py

data/curated/patent_traits.csv has one value per row, with the patent it is
printed in. Safe to run again: a value already on file is left alone, and a
value that was corrected in the list replaces the older one.
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402

CSV_PATH = ROOT / "data" / "curated" / "patent_traits.csv"
FIELDS = ("patent", "line", "trait", "value", "environment", "comparator", "excerpt")
KIND = "utility_patent_table"

_CM, _MM = ("cm", "morphology"), ("mm", "morphology")
TRAITS = {
    "relative_maturity": ("Relative maturity", "RM", "phenology"),
    "days_to_pollen": ("Days to 50% pollen shed", "days", "phenology"),
    "days_to_silk": ("Days to 50% silk", "days", "phenology"),
    "gdu_pollen": ("GDU to pollen shed", "GDU", "phenology"),
    "gdu_silk": ("GDU to silk", "GDU", "phenology"),
    "plant_height": ("Plant height", *_CM),
    "ear_height": ("Ear height", *_CM),
    "internode_length": ("Top ear internode length", *_CM),
    "tillers_per_plant": ("Tillers per plant", "count", "morphology"),
    "ears_per_stalk": ("Ears per stalk", "count", "morphology"),
    "leaf_length": ("Ear-node leaf length", *_CM),
    "leaf_width": ("Ear-node leaf width", *_CM),
    "tassel_branches": ("Tassel branch number", "count", "morphology"),
    "tassel_length": ("Tassel length", *_CM),
    "tassel_peduncle_length": ("Tassel peduncle length", *_CM),
    "tassel_spike_length": ("Tassel central-spike length", *_CM),
    "husk_extension": ("Husk extension", *_CM),
    "husk_leaf_length": ("Husk leaf length", *_CM),
    "shank_length": ("Shank length", *_CM),
    "ear_length": ("Ear length", *_CM),
    "ear_diameter": ("Ear diameter", *_CM),
    "ear_weight": ("Ear weight", "g", "morphology"),
    "cob_diameter": ("Cob diameter", *_CM),
    "kernel_rows": ("Kernel row number", "count", "morphology"),
    "kernels_per_row": ("Kernels per row", "count", "morphology"),
    "kernel_length": ("Kernel length", *_MM),
    "kernel_width": ("Kernel width", *_MM),
    "kernel_thickness": ("Kernel thickness", *_MM),
    "kernel_weight_100": ("Weight per 100 kernels", "g", "morphology"),
    "yield": ("Yield", "bu/ac", "agronomic"),
    "moisture": ("Harvest moisture", "%", "agronomic"),
    "test_weight": ("Test weight", "lb/bu", "agronomic"),
    "gca_yield": ("Combining ability for yield", "bu/ac", "agronomic"),
    "gca_moisture": ("Combining ability for moisture", "%", "agronomic"),
    "gca_test_weight": ("Combining ability for test weight", "lb/bu", "agronomic"),
}


def load(conn: sqlite3.Connection, rows) -> dict:
    conn.row_factory = sqlite3.Row
    ids = {}
    for name, iid in conn.execute("SELECT display_name, id FROM inbreds WHERE is_stub = 0 ORDER BY id DESC"):
        ids[name] = iid
    source = conn.execute("SELECT id FROM sources WHERE code = 'uspto_fpo'").fetchone()
    count = {"added": 0, "replaced": 0, "unchanged": 0, "line not on file": 0}
    for row in rows:
        iid = ids.get(row["line"])
        if iid is None:
            count["line not on file"] += 1
            continue
        name, unit, category = TRAITS[row["trait"]]
        ref, environment = "US" + row["patent"], row["environment"] or None
        new = (float(row["value"]), row["comparator"] or None, row["excerpt"] or None)
        old = conn.execute(
            """SELECT id, value_num, comparator, excerpt FROM traits
               WHERE inbred_id = ? AND trait_code = ? AND source_ref = ? AND source_kind = ?
                 AND environment IS ?""", (iid, row["trait"], ref, KIND, environment)).fetchone()
        if old and tuple(old)[1:] == new:
            count["unchanged"] += 1
        elif old:
            conn.execute("UPDATE traits SET value_num = ?, comparator = ?, excerpt = ? WHERE id = ?", (*new, old["id"]))
            if row["trait"] == "relative_maturity":
                conn.execute("UPDATE inbreds SET maturity_rm = NULL WHERE id = ? AND maturity_rm = ?", (iid, old["value_num"]))
            count["replaced"] += 1
        else:
            conn.execute(
                """INSERT INTO traits (inbred_id, trait_code, trait_name, value_num, comparator, excerpt,
                       unit, category, environment, source_kind, source_ref, confidence, source_id)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (iid, row["trait"], name, *new, unit, category, environment, KIND, ref, 0.9,
                 source["id"] if source else None))
            count["added"] += 1
    # The line's page, the map and the filters read a line's maturity from its own record.
    count["maturity filled in"] = conn.execute(
        """UPDATE inbreds SET maturity_rm = (SELECT value_num FROM traits t WHERE t.inbred_id = inbreds.id
               AND t.trait_code = 'relative_maturity' AND t.source_kind = ? ORDER BY t.id LIMIT 1)
           WHERE maturity_rm IS NULL AND id IN (SELECT inbred_id FROM traits
               WHERE trait_code = 'relative_maturity' AND source_kind = ?)""", (KIND, KIND)).rowcount
    conn.commit()
    return count


def drop_unlisted(conn: sqlite3.Connection, rows) -> int:
    """Remove values that are no longer on the list, such as a table now credited to another patent."""
    listed = {("US" + r["patent"], r["line"], r["trait"], r["environment"]) for r in rows}
    on_file = conn.execute(
        """SELECT t.id, t.source_ref, i.display_name, t.trait_code, IFNULL(t.environment, '')
           FROM traits t JOIN inbreds i ON i.id = t.inbred_id WHERE t.source_kind = ?""", (KIND,)).fetchall()
    gone = [(row[0],) for row in on_file if tuple(row)[1:] not in listed]
    conn.executemany("DELETE FROM traits WHERE id = ?", gone)
    conn.commit()
    return len(gone)


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    with open(CSV_PATH, newline="") as f:
        rows = list(csv.DictReader(f))
    print(load(conn, rows), "no longer listed, removed:", drop_unlisted(conn, rows))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main()
