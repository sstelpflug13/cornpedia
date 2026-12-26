#!/usr/bin/env python3
"""Load the hybrid trials printed in patents, and work out what each inbred line brings to its hybrids.

    python scripts/ingest_hybrid_trials.py

Reads data/curated/hybrid_trials.csv (scripts/read_hybrid_trials.py), combining_ability.csv and
tester_pairs.csv (scripts/read_combining_ability.py). The tables are built anew each time.
"""

from __future__ import annotations

import csv
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.combining_ability import Seen, abilities, beside_like_lines  # noqa: E402
from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.ingest import maturity  # noqa: E402
from cornpedia.ingest.build import compute_status_and_metrics  # noqa: E402
from cornpedia.ingest.same_trials import is_unnamed, line_in, name_hybrids  # noqa: E402
from cornpedia.ingest.trial_rows import FIELDS, TRAITS, family  # noqa: E402
from cornpedia.maturity import COLUMNS, best  # noqa: E402

CURATED = ROOT / "data" / "curated"
# Limagrain's long trait-version names are misread too often to say which rows are one hybrid; the others print too few.
WORKED_OUT = ("Pioneer", "Bayer", "Mycogen")
_CODE = re.compile(r"GE ?\d")  # Pioneer's internal numbers for parents it did not name


def _tables(conn: sqlite3.Connection) -> None:
    for name in ("hybrid_trials", "hybrid_ranks", "hybrid_parents_found", "line_ability"):
        conn.execute(f"DROP TABLE IF EXISTS {name}")
    conn.execute("CREATE TABLE hybrid_trials (id INTEGER PRIMARY KEY, {}, {}, family TEXT, hybrid_id INTEGER REFERENCES hybrids(id))".format(
        ", ".join(f"{f} {'INTEGER' if f in ('own', 'named', 'locations') else 'TEXT'}" for f in FIELDS[:8]),
        ", ".join(f"{t} REAL" for t in TRAITS)))
    # Parents that a hybrid's patent hides behind internal numbers, told from its trials in the parents' own patents.
    conn.execute("CREATE TABLE hybrid_parents_found (hybrid TEXT, line TEXT, PRIMARY KEY (hybrid, line)) WITHOUT ROWID")
    # basis: "blup" and "report" are printed by Pioneer, "trials" is worked out here.
    # value: against like lines. above: share of the ranked lines with a lower value; empty when the line is not ranked.
    conn.execute("CREATE TABLE line_ability (inbred_id INTEGER REFERENCES inbreds(id), basis TEXT, trait TEXT, family TEXT, printed REAL, "
                 "value REAL, error REAL, hybrids INTEGER, comparisons INTEGER, above REAL, of INTEGER, "
                 "PRIMARY KEY (inbred_id, basis, trait)) WITHOUT ROWID")


def set_parents(conn: sqlite3.Connection, found: Dict[str, frozenset]) -> None:
    """File the parents told from trials. A hybrid gets both, or keeps its printed codes and the one is noted."""
    line = {n: (i, pool) for i, n, pool in conn.execute("SELECT id, display_name, pool FROM inbreds")}
    for hybrid, lines in sorted(found.items()):
        lines = sorted((n for n in lines if n in line), key=lambda n: (line[n][1] != "SS", n))
        printed = conn.execute("SELECT id, female_name, male_name, female_id, male_id FROM hybrids WHERE name = ?", (hybrid,)).fetchone()
        if not lines or not printed or set(lines) <= set(printed[1:3]) and not conn.execute(
                "SELECT 1 FROM hybrids WHERE id = ? AND pedigree_raw LIKE 'GE%'", (printed[0],)).fetchone():
            continue
        conn.executemany("INSERT INTO hybrid_parents_found VALUES (?, ?)", [(hybrid, n) for n in lines])
        if len(lines) == 2:
            for old, new, other in zip(printed[3:], lines, reversed(lines)):
                conn.execute("UPDATE hybrid_links SET inbred_id = ?, other_parent_id = ? WHERE hybrid_id = ? AND inbred_id = ?",
                             (line[new][0], line[other][0], printed[0], old))
            conn.execute("UPDATE hybrids SET female_id = ?, male_id = ?, female_name = ?, male_name = ? WHERE id = ?",
                         (line[lines[0]][0], line[lines[1]][0], *lines, printed[0]))


def load_trials(conn: sqlite3.Connection, rows: Iterable[dict]) -> List[tuple]:
    """Fill hybrid_trials and return its usable rows with their company."""
    company = {n: family(c) for n, c in conn.execute("SELECT patent_no, coalesce(origin, assignee) FROM hybrids WHERE patent_no IS NOT NULL")}
    lines = {n: family(c) for n, c in conn.execute(
        "SELECT replace(replace(p.number, ',', ''), 'US', ''), coalesce(i.germplasm_origin, p.assignee) FROM protection p "
        "JOIN inbreds i ON i.id = p.inbred_id WHERE p.kind LIKE '%patent%' AND p.number IS NOT NULL")}
    of = defaultdict(list)
    for r in rows:
        of[(company if r["source"] == "hybrid patent" else lines).get(r["patent"], "?")].append(r)
    of["Pioneer"], found = name_hybrids(of["Pioneer"], list(TRAITS))
    set_parents(conn, found)
    ids = {name: i for i, name in conn.execute("SELECT id, name FROM hybrids")}
    sold = defaultdict(set)
    for name, *pair in conn.execute("SELECT name, female_name, male_name FROM hybrids"):
        sold[frozenset(pair)].add(name)
    marks = ", ".join("?" * (len(FIELDS) + 2))
    kept = []
    for group, some in of.items():
        for r in some:
            if " x " in r["hybrid"]:  # a cross printed by its parents, and sold under one name
                names = sold.get(frozenset(r["hybrid"].split(" x ")), ())
                if len(names) == 1:
                    r = {**r, "hybrid": next(iter(names))}
            conn.execute(f"INSERT INTO hybrid_trials ({', '.join(FIELDS)}, family, hybrid_id) VALUES ({marks})",
                         [r[f] if r[f] != "" else None for f in FIELDS] + [group, ids.get(r["hybrid"])])
            # "Control hybrid 1" is another hybrid in every patent, so it can link nothing.
            if r["named"] == "1" or is_unnamed(r["hybrid"]) or r["hybrid"] in ids or " x " in r["hybrid"]:
                kept.append((group, r))
    return kept


def parents_of(conn: sqlite3.Connection) -> Dict[str, Tuple[str, ...]]:
    known = {n: tuple(p for p in pair if p) for n, *pair in conn.execute("SELECT name, female_name, male_name FROM hybrids")}
    one = defaultdict(list)
    for hybrid, line in conn.execute("SELECT hybrid, line FROM hybrid_parents_found"):
        one[hybrid].append(line)
    return {**known, **{h: tuple(lines) for h, lines in one.items()}}


def from_trials(kept: Sequence[tuple], parents: Dict[str, tuple], pairs: Iterable[dict]) -> List[tuple]:
    """(company, "trials", line, trait, None, value, error, hybrids, comparisons, ranked) for every line in the trials."""
    seen = defaultdict(list)
    for group, r in kept:
        if group not in WORKED_OUT:
            continue
        name = r["hybrid"]
        named = (line_in(name),) if is_unnamed(name) else tuple(name.split(" x ")) if " x " in name else parents.get(name, ())
        entry = r["patent"] + " " + name if is_unnamed(name) else name
        for trait in TRAITS:
            if r[trait] != "":
                seen[group, trait].append(Seen((r["patent"], r["comparison"]), entry, named, float(r[trait])))
    testers = defaultdict(int)
    for p in pairs:
        for line in ("one", "two"):
            testers[p[line]] += 1
            seen["Pioneer", "yield"].append(Seen(
                (p["patent"], "testers", p["one"], p["two"]), "mean of " + p[line], (p[line],), float(p["yield_" + line]), True))
    return [(group, "trials", a.line, trait, None, a.value, a.error, a.hybrids, a.comparisons,
             a.hybrids > 1 or trait == "yield" and testers[a.line] > 0)
            for (group, trait), some in sorted(seen.items()) for a in abilities(some) if not _CODE.match(a.line)]


def from_print(rows: Iterable[dict]) -> List[tuple]:
    """The same fields for what Pioneer prints, one form for each line and trait."""
    best: Dict[tuple, dict] = {}
    level = defaultdict(list)
    for r in rows:
        if r["form"] == "mean":
            level[r["trait"]].append(float(r["value"]))
        basis = "blup" if r["form"] == "blup" else "report"
        old = best.get((basis, r["line"], r["trait"]))
        if not old or r["form"] == "percent" or old["form"] != "percent":
            best[basis, r["line"], r["trait"]] = r
    out = []
    for (basis, line, trait), r in sorted(best.items()):
        value = float(r["value"])
        if r["form"] == "percent":  # of the trial mean; lodging and snap are printed as the percent of plants NOT affected
            fine = trait.endswith("lodging") or trait == "brittle_snap"
            if len(level[trait]) < 5:
                continue
            usual = 100 - median(level[trait]) if fine else median(level[trait])
            value = (value / 100 - 1) * usual * (-1 if fine else 1)
        elif basis == "report" and any(b == "report" and t == trait and o["form"] == "percent" for (b, _, t), o in best.items()):
            continue  # a bare mean does not compare with percents
        out.append(("Pioneer", basis, line, trait, float(r["value"]), value, None, None, int(r["plots"] or 0) or None, True))
    return out


def load_abilities(conn: sqlite3.Connection, found: Sequence[tuple]) -> int:
    line = {r["display_name"]: (r["id"], best(r)[0], r["pool"]) for r in map(dict, conn.execute(
        "SELECT id, display_name, pool, {} FROM inbreds".format(", ".join(COLUMNS))))}
    year = {i: int(y) for i, y in conn.execute(
        "SELECT inbred_id, min(substr(coalesce(issue_date, application_date), 1, 4)) FROM protection "
        "WHERE coalesce(issue_date, application_date) != '' GROUP BY 1") if y and y.isdigit()}
    groups = defaultdict(list)
    for f in found:
        if f[2] in line and line[f[2]][1] is not None:  # with no maturity on file there are no like lines to hold it against
            groups[f[0], f[1], f[3]].append(f)
    n = 0
    for (group, basis, trait), some in groups.items():
        if len(some) < 10:
            continue
        info = [line[f[2]] for f in some]
        value = beside_like_lines([f[5] for f in some], [i[1] for i in info], [year.get(i[0]) for i in info], [i[2] for i in info])
        ranked = [v for v, f in zip(value, some) if f[9]]
        for f, (key, _, _), v in zip(some, info, value):
            above = sum(o < v for o in ranked) / len(ranked) if f[9] and ranked else None
            conn.execute("INSERT INTO line_ability VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                key, basis, trait, group, f[4], round(float(v), 2), None if f[6] is None else round(f[6], 2), f[7], f[8],
                None if above is None else round(above, 3), len(ranked)))
            n += 1
    return n


def load(conn: sqlite3.Connection, rows: Iterable[dict], printed: Iterable[dict] = (), pairs: Iterable[dict] = ()) -> str:
    _tables(conn)
    kept = load_trials(conn, rows)
    maturity.load(conn)  # a hybrid whose parents are now known tells something of their maturity
    n = load_abilities(conn, from_print(printed) + from_trials(kept, parents_of(conn), pairs))
    conn.execute("CREATE INDEX idx_trials_hybrid ON hybrid_trials(hybrid)")
    conn.execute("CREATE INDEX idx_trials_patent ON hybrid_trials(patent)")
    conn.commit()
    found = conn.execute("SELECT count(DISTINCT hybrid) FROM hybrid_parents_found").fetchone()[0]
    return "{} trial lines, parents told for {} hybrids, {} values of combining ability".format(
        conn.execute("SELECT count(*) FROM hybrid_trials").fetchone()[0], found, n)


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    files = [list(csv.DictReader(open(CURATED / name, newline=""))) for name in
             ("hybrid_trials.csv", "combining_ability.csv", "tester_pairs.csv")]
    print(load(conn, *files))
    compute_status_and_metrics(conn)
    # No trait is filed under a hybrid, so a full index over them only takes up room.
    conn.execute("DROP INDEX IF EXISTS idx_traits_hybrid")
    conn.execute("CREATE INDEX idx_traits_hybrid ON traits(hybrid_id) WHERE hybrid_id IS NOT NULL")
    conn.commit()
    conn.execute("VACUUM")
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main()
