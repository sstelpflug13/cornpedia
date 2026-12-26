"""What patent trials say about inbred lines and their hybrids, ready for the pages."""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from cornpedia.ingest.same_trials import is_unnamed, line_in
from cornpedia.ingest.trial_rows import TRAITS
from cornpedia.maturity import COLUMNS, best

SECTIONS = {
    "Grain": ("yield", "yield_per_moisture", "moisture", "test_weight", "silage_yield", "silage_moisture", "silage_starch", "silage_protein"),
    "Standing": ("stalk_lodging", "late_stalk_lodging", "root_lodging", "early_root_lodging", "brittle_snap", "dropped_ears", "stay_green"),
    "Plant": ("plant_height", "ear_height", "gdu_pollen", "gdu_silk", "seedling_vigor", "husk_cover"),
    "Disease and insects (plus is more resistant)": (
        "gls", "nlb", "slb", "goss_wilt", "stewarts_wilt", "anthracnose", "fusarium_ear_rot", "gibberella_ear_rot",
        "gibberella_stalk_rot", "diplodia", "common_rust", "southern_rust", "eyespot", "ecb", "head_smut"),
}
# Where a line's combining ability comes from, the surest first: menu label, and one sentence on it.
BASES = {
    "blup": ("Pioneer's breeding values (patents 2012 to 2020)",
             "Pioneer printed a breeding value for each of these lines, worked out from all trials of its hybrids and its relatives. "
             "Lines of one maturity were not all tested in the same places, so part of a gap can be the location."),
    "report": ("Pioneer's combining ability reports (patents 2005 to 2014)",
               "Pioneer printed how the line's hybrids did as a percent of the trial mean, over all their plots."),
    "trials": ("Worked out from trials beside check hybrids",
               "Worked out here from every printed trial of the line's hybrids, allowing for the other parent and the checks. "
               "A line needs two hybrids, or a table of its hybrids over several testers, to be listed."),
}
_CODE = re.compile(r"GE ?\d")


def on_file(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('hybrid_trials', 'line_ability')").fetchone()[0] == 2


def ability_of(conn: sqlite3.Connection, inbred_id: int) -> Tuple[Optional[str], Dict[str, List[dict]]]:
    """The line's surest basis, and its combining ability by section, each trait with the spread of the lines beside it."""
    found = defaultdict(dict)
    for basis, trait, family, value, error, hybrids, comparisons, above, of in conn.execute(
            "SELECT basis, trait, family, value, error, hybrids, comparisons, above, of FROM line_ability WHERE inbred_id = ?", (inbred_id,)):
        found[basis][trait] = (family, value, error, hybrids, comparisons, above, of)
    basis = next((b for b in BASES if "yield" in found[b]), next((b for b in BASES if found[b]), None))
    if not basis:
        return None, {}
    rows = {}
    for trait, (family, value, error, hybrids, comparisons, above, of) in found[basis].items():
        if of < 10:
            continue
        values = [v for v, in conn.execute(
            "SELECT value FROM line_ability WHERE basis = ? AND trait = ? AND family = ? AND above IS NOT NULL", (basis, trait, family))]
        name, unit, _ = TRAITS[trait]
        p5, middle, p95 = (float(np.percentile(values, q)) for q in (5, 50, 95))
        rows[trait] = {
            "name": name, "unit": "points" if unit.startswith("1-9") else unit, "value": value, "error": error, "hybrids": hybrids,
            "comparisons": comparisons, "above": above, "of": of, "family": family, "p5": p5, "median": middle, "p95": p95}
    out = {title: [rows[t] for t in traits if t in rows] for title, traits in SECTIONS.items()}
    return basis, {title: found_ for title, found_ in out.items() if found_}


def choices(conn: sqlite3.Connection) -> Dict[str, List[str]]:
    """Companies, and the bases each has enough lines for."""
    out: Dict[str, List[str]] = {}
    for family, basis in conn.execute(
            "SELECT family, basis FROM line_ability WHERE trait = 'yield' AND above IS NOT NULL GROUP BY 1, 2 "
            "HAVING count(*) >= 30 ORDER BY count(*) DESC"):
        out.setdefault(family, []).append(basis)
    return {f: sorted(b, key=list(BASES).index) for f, b in out.items()}


SHOWN = ("yield", "moisture", "test_weight", "plant_height", "stalk_lodging", "root_lodging")


def ability_table(conn: sqlite3.Connection, family: str, basis: str) -> pd.DataFrame:
    """Lines by the yield they bring to their hybrids, best first, with the other main traits beside it."""
    picks = ", ".join("max(CASE WHEN a.trait = '{0}' THEN a.value END) AS {0}".format(t) for t in SHOWN)
    df = pd.read_sql_query(
        "SELECT i.display_name AS line, i.slug, i.pool, {}, {}, "
        "max(CASE WHEN a.trait = 'yield' THEN a.error END) AS error, max(CASE WHEN a.trait = 'yield' THEN a.hybrids END) AS hybrids, "
        "max(CASE WHEN a.trait = 'yield' THEN a.above END) AS place, i.protection_status "
        "FROM line_ability a JOIN inbreds i ON i.id = a.inbred_id WHERE a.family = ? AND a.basis = ? "
        "GROUP BY a.inbred_id HAVING place IS NOT NULL ORDER BY yield DESC".format(", ".join("i." + c for c in COLUMNS), picks), conn, params=(family, basis))
    maturity = [best(line) for line in df[list(COLUMNS)].to_dict("records")]
    df["rm"], df["rm_from"] = [value for value, _ in maturity], [basis for _, basis in maturity]
    numbers = [*SHOWN, "error"]
    df[numbers] = df[numbers].astype(float).round(1)
    return df


def _parents(conn: sqlite3.Connection) -> Dict[str, Tuple[str, ...]]:
    found = {n: tuple(p for p in pair if p) for n, *pair in conn.execute(
        "SELECT name, female_name, male_name FROM hybrids WHERE name IN (SELECT hybrid FROM hybrid_trials)")}
    told = defaultdict(list)
    for hybrid, line in conn.execute("SELECT hybrid, line FROM hybrid_parents_found"):
        told[hybrid].append(line)
    for hybrid, lines in told.items():
        found[hybrid] = tuple(lines) + (() if len(lines) > 1 else ("another line",))
    return found


def cross(hybrid: str, parents: Dict[str, Tuple[str, ...]]) -> Tuple[str, str]:
    """A hybrid's own name, if it has one, and its two parents in words."""
    if is_unnamed(hybrid):
        again = re.search(r"\((\d)\)$", hybrid)
        return "", "{} × {}".format(line_in(hybrid), "a line the patent does not name" + (" (no. {})".format(again.group(1)) if again else ""))
    if " x " in hybrid:
        return "", hybrid.replace(" x ", " × ")
    pair = parents.get(hybrid, ())
    if len(pair) < 2:
        return hybrid, "not published" if not pair else pair[0] + " × not published"
    return hybrid, " × ".join("{} (Pioneer's code)".format(p) if _CODE.match(p) else p for p in pair)


def hybrids_of_line(conn: sqlite3.Connection, line: str) -> pd.DataFrame:
    """Each trialled hybrid of a line, and how far it was from the hybrids beside it, averaged over its comparisons."""
    known = _parents(conn)
    names = {h for h, pair in known.items() if line in pair}
    rows = conn.execute(
        "SELECT DISTINCT hybrid FROM hybrid_trials WHERE hybrid LIKE ? OR hybrid LIKE ? OR hybrid LIKE ?",
        ("Hybrid with " + line + "%", line + " x %", "% x " + line)).fetchall()
    names |= {h for h, in rows if line in ((line_in(h),) if is_unnamed(h) else h.split(" x "))}
    traits = ("yield", "moisture", "test_weight", "plant_height")
    out = []
    for name in sorted(names):
        beside = defaultdict(list)
        for patent, comparison, hybrid, *values in conn.execute(
                "SELECT patent, comparison, hybrid, {} FROM hybrid_trials WHERE (patent, comparison) IN "
                "(SELECT patent, comparison FROM hybrid_trials WHERE hybrid = ?)".format(", ".join(traits)), (name,)):
            beside[patent, comparison].append((hybrid, values))
        gaps = {t: [] for t in traits}
        others = set()
        for seen in beside.values():
            for k, t in enumerate(traits):
                mine = [v[k] for h, v in seen if h == name and v[k] is not None]
                rest = [v[k] for h, v in seen if h != name and v[k] is not None]
                if mine and rest:
                    gaps[t].append(mine[0] - sum(rest) / len(rest))
            others |= {h for h, _ in seen if h != name}
        sold, pair = cross(name, known)
        if any(gaps.values()):
            out.append({"parents": pair, "sold as": sold, "beside": ", ".join(sorted(others)[:4]) + (" and {} more".format(len(others) - 4) if len(others) > 4 else ""),
                        "comparisons": len(beside), **{t: round(sum(g) / len(g), 1) if g else None for t, g in gaps.items()}})
    df = pd.DataFrame(out)
    return df if df.empty else df.sort_values("yield", ascending=False, na_position="last").reset_index(drop=True)


def comparisons_of(conn: sqlite3.Connection, hybrid: Optional[str] = None, line: Optional[str] = None) -> pd.DataFrame:
    """Every printed comparison a hybrid is in, or every one in a line's own patent, with the parents of each hybrid."""
    if hybrid:
        where, value = "(patent, comparison) IN (SELECT patent, comparison FROM hybrid_trials WHERE hybrid = ?)", hybrid
    else:
        where, value = "source = 'inbred patent' AND subject = ?", line
    df = pd.read_sql_query(
        f"SELECT patent, comparison, hybrid, {', '.join(TRAITS)} FROM hybrid_trials WHERE {where} ORDER BY patent, comparison, own DESC, id",
        conn, params=(value,)).dropna(axis=1, how="all")
    if df.empty:
        return df
    df["comparison"] = (df["patent"] + df["comparison"]).factorize()[0] + 1
    known = _parents(conn)
    named = [cross(h, known) for h in df["hybrid"]]
    df["hybrid"] = [name for name, _ in named]
    df.insert(3, "parents", [pair for _, pair in named])
    return df.rename(columns={t: "{} ({})".format(n, u) for t, (n, u, _) in TRAITS.items()})
