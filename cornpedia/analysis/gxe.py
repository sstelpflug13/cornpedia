"""G2F G×E yield surfaces via pedigree H (A-only until a VCF is loaded).

For a query hybrid F × M, each G2F plot of hybrid Gf × Gm is weighted by

    w = max( H(F,Gf)*H(M,Gm), H(F,Gm)*H(M,Gf) )

H is pedigree kinship: 1 if same line, otherwise cosine of founder-blood
vectors (pedigree_path). Plots with w below a floor are ignored. State is
taken from the G2F `state` field or inferred from the location code (IAH4→IA).
County cells in the Pioneer 12-state belt inherit their state's weighted mean.
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import pandas as pd

from cornpedia.viz.map import STATE_ABBR, belt_counties

STATE_NAME = {
    "iowa": "IA", "illinois": "IL", "indiana": "IN", "ohio": "OH",
    "missouri": "MO", "minnesota": "MN", "wisconsin": "WI", "nebraska": "NE",
    "kansas": "KS", "south dakota": "SD", "north dakota": "ND", "michigan": "MI",
    "texas": "TX", "georgia": "GA", "delaware": "DE", "new york": "NY",
    "north carolina": "NC", "south carolina": "SC",
}
STATE_TO_FIPS = {abbr: fips for fips, abbr in STATE_ABBR.items()}
_CACHE: Dict[int, dict] = {}


def _norm_state(state, location) -> Optional[str]:
    raw = (state or "").strip()
    if raw:
        up = raw.upper().replace(".", "")
        if len(up) == 2 and up.isalpha():
            return up
        mapped = STATE_NAME.get(raw.lower())
        if mapped:
            return mapped
    loc = (location or "").strip().upper()
    if len(loc) >= 2 and loc[:2].isalpha():
        return loc[:2]
    return None


def _founder_vecs(conn: sqlite3.Connection) -> Dict[int, Dict[int, float]]:
    vecs: Dict[int, Dict[int, float]] = defaultdict(dict)
    for r in conn.execute(
        """
        SELECT inbred_id, founder_id, contribution
        FROM founder_contributions
        WHERE method='pedigree_path' AND contribution >= 0.02
        """
    ):
        vecs[int(r["inbred_id"])][int(r["founder_id"])] = float(r["contribution"])
    return vecs


def _cosine(a: Dict[int, float], b: Dict[int, float]) -> float:
    if not a or not b:
        return 0.0
    keys = set(a) | set(b)
    dot = sum(a.get(k, 0.0) * b.get(k, 0.0) for k in keys)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na <= 0 or nb <= 0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def kinship(fid: int, oid: int, vecs: Dict[int, Dict[int, float]]) -> float:
    if fid == oid:
        return 1.0
    return _cosine(vecs.get(fid, {}), vecs.get(oid, {}))


def _training_hybrids(conn: sqlite3.Connection) -> List[dict]:
    rows = conn.execute(
        """
        SELECT female_id, male_id, location, state,
               AVG(yield_bu) AS yld, COUNT(*) AS n
        FROM g2f_plots
        WHERE yield_bu IS NOT NULL
          AND female_id IS NOT NULL AND male_id IS NOT NULL
        GROUP BY female_id, male_id, location, state
        """
    ).fetchall()
    out = []
    for r in rows:
        st = _norm_state(r["state"], r["location"])
        if not st:
            continue
        out.append(
            {
                "female_id": int(r["female_id"]),
                "male_id": int(r["male_id"]),
                "state": st,
                "yld": float(r["yld"]),
                "n": int(r["n"]),
            }
        )
    return out


def _graph(conn: sqlite3.Connection) -> dict:
    key = id(conn)
    if key not in _CACHE:
        _CACHE[key] = {"vecs": _founder_vecs(conn), "hybrids": _training_hybrids(conn)}
    return _CACHE[key]


def predict_g2f_h(
    conn: sqlite3.Connection,
    female_id: int,
    male_id: int,
    min_w: float = 0.08,
) -> Tuple[pd.DataFrame, dict]:
    """Return county-level frame (env_key, env_name, predicted_value, confidence) + meta."""
    g = _graph(conn)
    vecs, train = g["vecs"], g["hybrids"]
    acc = defaultdict(lambda: [0.0, 0.0, 0.0])  # wsum, yw, n
    used = 0
    for rec in train:
        w = max(
            kinship(female_id, rec["female_id"], vecs) * kinship(male_id, rec["male_id"], vecs),
            kinship(female_id, rec["male_id"], vecs) * kinship(male_id, rec["female_id"], vecs),
        )
        if w < min_w:
            continue
        wt = w * math.log1p(rec["n"])
        bucket = acc[rec["state"]]
        bucket[0] += wt
        bucket[1] += wt * rec["yld"]
        bucket[2] += rec["n"]
        used += 1
    state_pred = {}
    for st, (wsum, yw, n) in acc.items():
        if wsum <= 0:
            continue
        state_pred[st] = (yw / wsum, wsum, n)

    rows = []
    for fips, name in belt_counties():
        st = STATE_ABBR.get(fips[:2])
        if not st or st not in state_pred:
            continue
        yld, wsum, n = state_pred[st]
        conf = min(0.72, 0.22 + 0.12 * math.log1p(n) + 0.15 * min(wsum, 3.0))
        rows.append(
            {
                "env_key": fips,
                "env_name": name,
                "predicted_value": round(yld, 1),
                "confidence": round(conf, 3),
                "state": st,
                "n_plots": int(n),
            }
        )
    meta = {
        "n_train_cells": used,
        "n_states": len(state_pred),
        "method": "g2f_h_pedigree",
        "states": sorted(state_pred),
        "mean_yield": round(
            sum(v[0] for v in state_pred.values()) / len(state_pred), 1
        ) if state_pred else None,
    }
    return pd.DataFrame(rows), meta


def g2f_related_testers(conn: sqlite3.Connection, inbred_id: int, limit: int = 8) -> pd.DataFrame:
    """G2F parents ranked by pedigree kinship to the focal line (context-only dropped)."""
    g = _graph(conn)
    vecs = g["vecs"]
    src = conn.execute("SELECT pool FROM inbreds WHERE id=?", (inbred_id,)).fetchone()
    src_pool = src["pool"] if src else None
    opp = "NSS" if src_pool == "SS" else "SS" if src_pool == "NSS" else None
    counts = defaultdict(int)
    for rec in g["hybrids"]:
        counts[rec["female_id"]] += rec["n"]
        counts[rec["male_id"]] += rec["n"]
    counts.pop(inbred_id, None)
    if not counts:
        return pd.DataFrame()
    ids = list(counts)
    q = ",".join("?" * len(ids))
    names = pd.read_sql_query(
        """
        SELECT id, display_name, slug, pool, usage
        FROM inbreds
        WHERE id IN ({}) AND IFNULL(g2f_context, 0)=0 AND is_stub=0
        """.format(q),
        conn,
        params=ids,
    )
    if names.empty:
        return names
    names["n_plots"] = names["id"].map(lambda i: counts[int(i)])
    names["kinship"] = names["id"].map(lambda i: kinship(inbred_id, int(i), vecs))
    names["_opp"] = (names["pool"] == opp).astype(int) if opp else 0
    names = names[(names["kinship"] >= 0.05) | (names["display_name"].isin(
        ["LH195", "LH244", "PHZ51", "PHP02", "LH185", "B73", "Mo17"]
    ))]
    return names.sort_values(["_opp", "kinship", "n_plots"], ascending=False).head(limit)
