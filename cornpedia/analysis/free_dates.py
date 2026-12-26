"""When the last patent or certificate on file for a line ends."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date
from typing import Dict, List, Optional, Tuple

import pandas as pd

from cornpedia.maturity import COLUMNS, best
from cornpedia.names import company_fold
from cornpedia.status import add_years, parse_date


def last_end(records: List[dict]) -> Tuple[Optional[date], Optional[dict]]:
    """The latest end among a line's records, or (None, None) while any end is unknown.

    An application that was withdrawn never gave protection, so it is passed over.
    """
    latest, by = None, None
    for rec in records:
        ends = parse_date(rec["expiration_date"])
        if ends is None and rec["kind"] == "patent" and not rec["abandoned"]:
            filed = parse_date(rec["application_date"])
            ends = parse_date(rec.get("term_expiration_date")) or (add_years(filed, 20) if filed else None)
        if ends is None:
            if rec["abandoned"]:
                continue
            return None, None
        if latest is None or ends > latest:
            latest, by = ends, rec
    return latest, by


def free_dates(conn: sqlite3.Connection) -> pd.DataFrame:
    """One row per protected line whose every record has an end date, earliest first."""
    records: Dict[int, List[dict]] = defaultdict(list)
    cursor = conn.execute(
        "SELECT inbred_id, kind, number, application_date, expiration_date, "
        "term_expiration_date, abandoned "
        "FROM protection WHERE inbred_id IS NOT NULL"
    )
    names = [c[0] for c in cursor.description]
    for row in cursor:
        rec = dict(zip(names, row))
        records[rec["inbred_id"]].append(rec)
    lines = pd.read_sql_query(
        """SELECT id, display_name, slug, pool, heterotic_primary, germplasm_origin, {},
                  pedigree_raw, protection_status, n_patented_progeny, n_commercial_hybrids
           FROM inbreds WHERE is_stub=0 AND IFNULL(g2f_context, 0)=0""".format(", ".join(COLUMNS)),
        conn,
    )
    for column in ("pool", "heterotic_primary", "pedigree_raw"):
        lines[column] = lines[column].astype(object).where(lines[column].notna(), None)
    maturities = [best(line) for line in lines[list(COLUMNS)].to_dict("records")]
    lines["rm"] = pd.Series([value for value, _ in maturities], lines.index, dtype=float)
    lines["rm_basis"] = [basis for _, basis in maturities]
    ends, kinds, numbers = [], [], []
    for iid in lines["id"]:
        when, rec = last_end(records.get(iid, []))
        ends.append(when.isoformat() if when else None)
        kinds.append(rec["kind"] if rec else None)
        numbers.append(rec["number"] if rec else None)
    lines["ends"], lines["kind"], lines["number"] = ends, kinds, numbers
    lines["company"] = lines["germplasm_origin"].map(company_fold)
    lines["records"] = lines["id"].map(lambda i: len(records.get(i, [])))
    return lines.dropna(subset=["ends"]).sort_values(["ends", "display_name"]).reset_index(drop=True)
