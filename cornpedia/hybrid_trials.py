"""Patent trial results of hybrids: the ranking they allow and the comparisons behind it."""

from __future__ import annotations

import re
import sqlite3
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from cornpedia.ingest.trial_rows import TRAITS

SECTIONS = {
    "Grain": ("yield", "yield_per_moisture", "moisture", "test_weight", "silage_yield", "silage_moisture", "silage_starch", "silage_protein"),
    "Standing": ("stalk_lodging", "late_stalk_lodging", "root_lodging", "early_root_lodging", "brittle_snap", "dropped_ears", "stay_green"),
    "Plant": ("plant_height", "ear_height", "gdu_pollen", "gdu_silk", "seedling_vigor", "husk_cover"),
    "Disease and insects (9 is best)": (
        "gls", "nlb", "slb", "goss_wilt", "stewarts_wilt", "anthracnose", "fusarium_ear_rot", "gibberella_ear_rot",
        "gibberella_stalk_rot", "diplodia", "common_rust", "southern_rust", "eyespot", "ecb", "head_smut"),
}


def on_file(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('hybrid_trials', 'hybrid_ranks')").fetchone()[0] == 2


def ranks_of(conn: sqlite3.Connection, hybrid: str) -> Dict[str, List[dict]]:
    """The hybrid's estimate for each trait, with the spread of the hybrids it is connected to."""
    found = {}
    for family, trait, group, estimate, error, comparisons, place, of in conn.execute(
            "SELECT family, trait, grp, estimate, error, comparisons, rank, of FROM hybrid_ranks WHERE hybrid = ?", (hybrid,)):
        values = np.array([v for v, in conn.execute(
            "SELECT estimate FROM hybrid_ranks WHERE family = ? AND trait = ? AND grp = ?", (family, trait, group))])
        name, unit, _ = TRAITS[trait]
        found[trait] = {
            "name": name, "unit": "" if unit.startswith("1-9") else unit, "value": estimate, "error": error, "of": of,
            "comparisons": comparisons, "above": float((values < estimate).mean()),
            "p5": float(np.percentile(values, 5)), "p95": float(np.percentile(values, 95)), "median": float(np.median(values)),
        }
    out = {title: [found[t] for t in traits if t in found] for title, traits in SECTIONS.items()}
    return {title: rows for title, rows in out.items() if rows}


def ranking(conn: sqlite3.Connection, family: str, trait: str) -> pd.DataFrame:
    """The largest connected group of a company's hybrids, best first."""
    df = pd.read_sql_query(
        "SELECT r.rank, r.hybrid, h.slug, h.female_name, h.male_name, r.estimate, r.error, r.comparisons, m.estimate AS moisture "
        "FROM hybrid_ranks r LEFT JOIN hybrids h ON h.id = r.hybrid_id "
        "LEFT JOIN hybrid_ranks m ON m.family = r.family AND m.hybrid = r.hybrid AND m.trait = 'moisture' AND m.grp = 1 AND r.trait != 'moisture' "
        "WHERE r.family = ? AND r.trait = ? AND r.grp = 1 ORDER BY r.rank", conn, params=(family, trait))
    df[["estimate", "error", "moisture"]] = df[["estimate", "error", "moisture"]].astype(float).round(1)
    df[["female_name", "male_name"]] = df[["female_name", "male_name"]].fillna("")
    slugs = dict(conn.execute("SELECT display_name, slug FROM inbreds"))
    df["line_slug"] = [slugs.get(re.sub(r" \(\d\)$", "", h[12:])) if h.startswith("Hybrid with ") else None for h in df["hybrid"]]
    if TRAITS[trait][2] is False:  # the lowest is the best
        df = df.iloc[::-1].reset_index(drop=True)
        df["rank"] = range(1, len(df) + 1)
    return df


def choices(conn: sqlite3.Connection) -> Dict[str, List[str]]:
    """Companies and the traits each has a ranking for, largest first."""
    out: Dict[str, List[str]] = {}
    for family, trait, _ in conn.execute(
            "SELECT family, trait, count(*) AS n FROM hybrid_ranks WHERE grp = 1 GROUP BY 1, 2 HAVING n >= 30 ORDER BY n DESC"):
        out.setdefault(family, []).append(trait)
    order = list(TRAITS)
    return {f: sorted(t, key=order.index) for f, t in out.items()}


def comparisons_of(conn: sqlite3.Connection, hybrid: Optional[str] = None, line: Optional[str] = None) -> pd.DataFrame:
    """Every printed comparison a hybrid is in, or every one in a line's own patent."""
    if hybrid:
        where, value = "(patent, comparison) IN (SELECT patent, comparison FROM hybrid_trials WHERE hybrid = ?)", hybrid
    else:
        where, value = "source = 'inbred patent' AND subject = ?", line
    df = pd.read_sql_query(
        f"SELECT patent, comparison, hybrid, {', '.join(TRAITS)} FROM hybrid_trials WHERE {where} ORDER BY patent, comparison, own DESC, id",
        conn, params=(value,)).dropna(axis=1, how="all")
    df["comparison"] = (df["patent"] + df["comparison"]).factorize()[0] + 1 if not df.empty else df["comparison"]
    return df.rename(columns={t: "{} ({})".format(n, u) for t, (n, u, _) in TRAITS.items()})
