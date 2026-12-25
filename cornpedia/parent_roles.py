"""Which parent of a hybrid is the female and which the male, inferred.

A patent may name two parents without saying which is which, so this weighs three signs:

order    the female is written first
record   the side a line takes in its *other* patented hybrids (this hybrid is not counted)
pool     Stiff Stalk lines are normally the female, Non-Stiff Stalk lines the male

A sign that is missing or mixed is reported as such. Nothing here is a stated fact.
The pool sign is weakest in early corn: of Pioneer's patented hybrids with both pools on file,
the first parent is Non-Stiff Stalk in 1% above 95 days, 21% at 81-95 and 32% at 80 or less.
"""

from __future__ import annotations

import sqlite3
from typing import Dict, Optional

VERDICTS = {
    "agree": "All three signs agree",
    "partial": "Likely, but a sign is missing or mixed",
    "order only": "Written order only",
    "conflict": "The signs disagree",
    "missing": "A parent is not on file",
}
SAME_SIDE = 0.9  # share of a line's other hybrids on one side that counts as a clear record


def _record(conn: sqlite3.Connection, line_id: int, hybrid_id: int) -> Dict[str, int]:
    row = conn.execute(
        "SELECT SUM(female_id=?) AS first, SUM(male_id=?) AS second FROM hybrids "
        "WHERE id<>? AND (female_id=? OR male_id=?)", (line_id, line_id, hybrid_id, line_id, line_id),
    ).fetchone()
    return {"first": row["first"] or 0, "second": row["second"] or 0}


def _side(rec: Dict[str, int]) -> Optional[str]:
    total = rec["first"] + rec["second"]
    if not total:
        return None
    share = rec["first"] / total
    return "first" if share >= SAME_SIDE else "second" if share <= 1 - SAME_SIDE else "mixed"


def infer_roles(conn: sqlite3.Connection, hybrid_id: int) -> Dict[str, object]:
    """female, male, verdict and the reasons.

    Verdicts: "agree" all three signs; "partial" some are missing or mixed; "order only" nothing
    but the written order; "conflict" a sign points the other way, so no side is given;
    "missing" a parent is not on file.
    """
    h = conn.execute(
        "SELECT h.id, f.id AS f_id, m.id AS m_id, f.display_name AS f_name, m.display_name AS m_name, "
        "f.pool AS f_pool, m.pool AS m_pool, h.female2_id, h.male2_id FROM hybrids h "
        "LEFT JOIN inbreds f ON f.id=h.female_id LEFT JOIN inbreds m ON m.id=h.male_id WHERE h.id=?",
        (hybrid_id,),
    ).fetchone()
    out: Dict[str, object] = {"female": None, "male": None, "verdict": "missing", "first": None, "second": None,
                              "pool": None, "reasons": []}
    if h is None or not h["f_id"] or not h["m_id"]:
        out["reasons"] = ["the two parents are not both on file"]
        return out
    first, second = _record(conn, h["f_id"], h["id"]), _record(conn, h["m_id"], h["id"])
    out.update(first=first, second=second, female=h["f_name"], male=h["m_name"])
    reasons, against, support, gaps = [], 0, 0, 0

    pools = (h["f_pool"], h["m_pool"])
    if pools == ("SS", "NSS"):
        out["pool"], support = "agrees", support + 1
    elif pools == ("NSS", "SS"):
        out["pool"], against = "against", against + 1
        reasons.append("the parent written first is Non-Stiff Stalk and the second is Stiff Stalk")
    else:
        out["pool"], gaps = "missing", gaps + 1
        reasons.append("both parents are in the same pool" if pools[0] == pools[1] and pools[0] in ("SS", "NSS")
                       else "the pool of {} is not on file".format(" and ".join(
                           n for n, p in ((h["f_name"], pools[0]), (h["m_name"], pools[1])) if p not in ("SS", "NSS"))))

    clear = 0
    for name, rec, expected in ((h["f_name"], first, "first"), (h["m_name"], second, "second")):
        side = _side(rec)
        if side == expected:
            clear += 1
        elif side is not None:
            against += side != "mixed"
            gaps += side == "mixed"
            reasons.append("{} is written first in {} and second in {} of its other hybrids".format(
                name, rec["first"], rec["second"]))
    if clear:
        support += 1
    else:
        gaps += 1
        if first["first"] + first["second"] + second["first"] + second["second"] == 0:
            reasons.append("neither parent has another patented hybrid")
    out["reasons"] = reasons
    if against:
        out["verdict"] = "conflict"
    elif support == 2 and not gaps:
        out["verdict"] = "agree"
    else:
        out["verdict"] = "partial" if support else "order only"
    if against:
        out["female"] = out["male"] = None
    return out
