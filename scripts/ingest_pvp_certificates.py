#!/usr/bin/env python3
"""Load the trait values read from the scanned PVP certificates.

    python scripts/ingest_pvp_certificates.py

data/curated/pvp_traits.csv has one value per row with the certificate and page it is on; it is
written by scripts/read_pvp_certificates.py. Safe to run again: the certificates' values are
replaced by what the list says now, and values from other sources are not touched.
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.analysis.measured import DISEASE  # noqa: E402
from cornpedia.ingest.marks import DOUBTFUL, FROM_PLANTING, START_UNCLEAR  # noqa: E402
from cornpedia.ingest.trait_checks import believable, settled_marks  # noqa: E402
from scripts.ingest_patent_tables import TRAITS  # noqa: E402

CSV_PATH = ROOT / "data" / "curated" / "pvp_traits.csv"
KIND = "pvp"
MARK = "PVP certificate"
IN_CM = ("ear_diameter", "cob_diameter")  # printed in mm, kept in cm


def record(row: dict) -> tuple:
    """(trait_code, trait_name, value, unit, category, environment, excerpt) as the site keeps it."""
    code, printed = row["trait"], float(row["value"])
    if code in DISEASE or code in ("mdmv", "head_smut"):
        name = {"mdmv": "Maize dwarf mosaic virus", "head_smut": "Head smut"}.get(code) or DISEASE[code].name
        unit, category, said = "score", "disease", f"{printed:g} on a scale of 1 to 9"
    else:
        name, unit, category = TRAITS[code]
        said = f"{printed:g} {'mm' if code in IN_CM else unit}"
    value = round(printed / 10, 2) if code in IN_CM else printed
    environment = {"from planting": FROM_PLANTING, "start unclear": START_UNCLEAR}.get(row["basis"])
    if environment is None and not believable(code, value):
        environment = DOUBTFUL
    page = f", page {row['page']}" if row["page"] else ""
    counted = {"start unclear": ", printed as from emergence"}.get(
        row["basis"], f", counted {row['basis']}" if row["basis"].startswith("from ") else "")
    return code, name, value, unit, category, environment, f"{MARK}{page}: {name.lower()} {said}{counted}"


def load(conn: sqlite3.Connection, rows) -> dict:
    ids = {name: iid for name, iid in conn.execute(
        "SELECT display_name, id FROM inbreds WHERE is_stub = 0 ORDER BY id DESC")}
    source = conn.execute("SELECT id FROM sources WHERE code = 'ams_pvp_exhibit'").fetchone()
    want, unknown, marks = {}, 0, settled_marks()
    for row in rows:
        if row["line"] not in ids:
            unknown += 1
            continue
        code, *rest = record(row)
        rest[4] = marks.get(("PVP" + row["certificate"], row["line"], code), rest[4])
        want[ids[row["line"]], "PVP" + row["certificate"], code] = tuple(rest)
    have = {(iid, ref, code): (row_id, tuple(rest)) for row_id, iid, ref, code, *rest in conn.execute(
        """SELECT id, inbred_id, source_ref, trait_code, trait_name, value_num, unit, category, environment, excerpt
           FROM traits WHERE source_kind = ? AND excerpt LIKE ?""", (KIND, MARK + "%"))}
    gone = [(row_id,) for key, (row_id, old) in have.items() if want.get(key) != old]
    new = [(key, rest) for key, rest in want.items() if have.get(key, (0, None))[1] != rest]
    conn.executemany("DELETE FROM traits WHERE id = ?", gone)
    conn.executemany(
        """INSERT INTO traits (inbred_id, source_ref, trait_code, trait_name, value_num, unit, category, environment,
               excerpt, source_kind, confidence, source_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        [(*key, *rest, KIND, 0.9, source[0] if source else None) for key, rest in new])
    conn.commit()
    return {"added": len(new), "removed": len(gone), "unchanged": len(want) - len(new), "line not on file": unknown}


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    with open(CSV_PATH, newline="") as f:
        print(load(conn, csv.DictReader(f)))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main()
