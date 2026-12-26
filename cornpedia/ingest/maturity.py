"""Relative maturity (ERM) for lines whose record had none.

1. Values printed in a line's patent or certificate that were missed, from
   ``data/curated/line_maturity.csv``, and printed ranges, which now count as their middle.
2. For any line not given a number, the average of its hybrids (Scott's choice, 2026-12-26),
   kept in its own columns. A line with neither a range nor hybrids takes the average of its
   two parents.

Lines that do have a printed number show how close the estimates come (2026-12-26). One hybrid is
within 3 days for 78% of 551 lines, six or more for 84% of 216, and both parents for 69% of 751.
One parent alone (55%) and heat units (27-44%) were too far out to use.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.names import RM_LIMITS, read_maturity

MATURITY_CSV = DATA / "curated" / "line_maturity.csv"
PRINTED = {"line RM", "hybrid RM", "range"}
TEST_HYBRID = "test hybrid"


def read_printed(path: Path = MATURITY_CSV) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        low, high = float(row["low"]), float(row["high"])
        if row["kind"] not in PRINTED | {TEST_HYBRID} or not RM_LIMITS[0] <= low <= high <= RM_LIMITS[1]:
            raise ValueError("unusable row: {}".format(row))
    return rows


def fill_printed(conn: sqlite3.Connection, rows: List[Dict[str, str]]) -> int:
    """Set ``maturity_rm`` and what it rests on. Only blank or worded values are replaced."""
    listed = {r["line"]: r for r in rows if r["kind"] in PRINTED}
    changed = 0
    for iid, name, raw, rm, basis in conn.execute(
        "SELECT id, display_name, maturity_raw, maturity_rm, maturity_basis FROM inbreds"
    ).fetchall():
        value, kind = read_maturity(raw)
        row = listed.get(name)
        if row and kind != "number":
            low, high = float(row["low"]), float(row["high"])
            value, kind = (low + high) / 2, "number" if low == high else "range"
            raw = raw or ("{:g}" if low == high else "{:g}-{:g}").format(low, high)
        elif kind is None and rm is not None:  # read from the patent's own table
            value, kind = rm, "number"
        if (value, kind) != (rm, basis):
            conn.execute("UPDATE inbreds SET maturity_raw=?, maturity_rm=?, maturity_basis=? WHERE id=?",
                         (raw, value, kind, iid))
            changed += 1
    return changed


def _number(text: Optional[str]) -> Optional[float]:
    if not re.fullmatch(r"\s*\d{2,3}(\.\d+)?\s*", text or ""):
        return None
    return float(text) if RM_LIMITS[0] <= float(text) <= RM_LIMITS[1] else None


def estimates(conn: sqlite3.Connection, rows: List[Dict[str, str]]) -> Dict[int, tuple]:
    """Line id: (value, from, how many, lowest, highest), for lines with no printed number."""
    lines = {r[0]: r[1:] for r in conn.execute(
        "SELECT id, display_name, maturity_rm, maturity_basis, female_parent_id, male_parent_id, is_stub FROM inbreds")}
    hybrids: Dict[int, List[float]] = defaultdict(list)
    for female, male, text in conn.execute("SELECT female_id, male_id, maturity_raw FROM hybrids"):
        value = _number(text)
        if value:
            for parent in {female, male} - {None}:
                hybrids[parent].append(value)
    ids = {r[0]: i for i, r in lines.items()}
    for row in rows:
        if row["kind"] == TEST_HYBRID and row["line"] in ids:
            hybrids[ids[row["line"]]].append(float(row["low"]))

    known = {i: mean(v) for i, v in hybrids.items() if i in lines}
    known.update({i: r[1] for i, r in lines.items() if r[1] is not None and r[2] in ("number", "range")})
    out = {}
    for iid, (_, _, basis, female, male, stub) in lines.items():
        if stub or basis == "number":
            continue
        if hybrids.get(iid):
            values, source = hybrids[iid], "hybrids"
        elif basis != "range" and female in known and male in known and len({female, male, iid}) == 3:
            values, source = [known[female], known[male]], "parents"
        else:
            continue
        out[iid] = (round(mean(values), 1), source, len(values), round(min(values), 1), round(max(values), 1))
    return out


def fill_estimates(conn: sqlite3.Connection, rows: List[Dict[str, str]]) -> int:
    new = estimates(conn, rows)
    columns = "maturity_est, maturity_est_from, maturity_est_n, maturity_est_low, maturity_est_high"
    changed = 0
    for iid, *old in conn.execute("SELECT id, {} FROM inbreds".format(columns)).fetchall():
        value = new.get(iid, (None,) * 5)
        if tuple(old) != value:
            conn.execute("UPDATE inbreds SET ({}) = (?,?,?,?,?) WHERE id=?".format(columns), (*value, iid))
            changed += 1
    return changed


def load(conn: sqlite3.Connection) -> Dict[str, int]:
    """A second run changes nothing."""
    rows = read_printed()
    return {"printed": fill_printed(conn, rows), "estimated": fill_estimates(conn, rows)}
