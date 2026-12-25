"""Short guided stories for the map: a few steps, each a sentence and the lines it is about.

Every number is counted from the database when the page is built.
"""

from __future__ import annotations

import sqlite3
from statistics import median
from typing import Dict, List, Optional

from cornpedia.analysis.measured import Measured
from cornpedia.hybrid_origins import HybridOrigins
from cornpedia.queries import descendants

DEKALB = {"DeKalb", "Monsanto", "Monsanto / Bayer"}


def _spread_of_a_hybrid(origins: HybridOrigins, ids: Dict[str, int]) -> dict:
    lines = origins.lines_from("P3737")
    direct = [r for r in lines if r["direct"]]
    return {"title": "How P3737 spread", "steps": [
        ["P3737 was a Pioneer hybrid, PHG29 × PHG47. Both parents are Non-Stiff Stalk lines.",
         [ids["PHG29"], ids["PHG47"]]],
        ["{} lines from {} other companies name P3737 itself as a parent.".format(
            len(direct), len({r["firm"] for r in direct})), [r["id"] for r in direct]],
        ["Their offspring carried it on. In all, {:,} lines from {} companies outside Pioneer trace back to it.".format(
            len(lines), len({r["firm"] for r in lines})), [r["id"] for r in lines]],
    ]}


def _family_of(conn: sqlite3.Connection, ids: Dict[str, int]) -> dict:
    family = descendants(conn, ids["B73"], 20)
    children = [r["id"] for r in family if r["generation"] == 1]
    return {"title": "The family of B73", "steps": [
        ["B73 is a public Stiff Stalk line from Iowa State University.", [ids["B73"]]],
        ["{} lines name B73 directly as a parent.".format(len(children)), [ids["B73"], *children]],
        ["Counting every generation, {:,} lines descend from it. {:,} of them are Stiff Stalk.".format(
            len(family), sum(r["pool"] == "SS" for r in family)), [ids["B73"], *(r["id"] for r in family)]],
    ]}


def _fbll(conn: sqlite3.Connection, ids: Dict[str, int]) -> dict:
    firm = dict(conn.execute("SELECT id, germplasm_origin FROM inbreds").fetchall())
    family = [r["id"] for r in descendants(conn, ids["FBLL"], 20)]
    home = [i for i in family if firm[i] in DEKALB]
    away = [i for i in family if "Syngenta" in (firm[i] or "")]
    through = {r["id"] for r in descendants(conn, ids["NP2460"], 20)}.intersection(away)
    entry = [ids["NP2674"], ids["EFX623"]]
    return {"title": "FBLL, from DeKalb to Syngenta", "steps": [
        ["FBLL is a DeKalb Stiff Stalk line.", [ids["FBLL"]]],
        ["{} DeKalb, Monsanto and Bayer lines descend from it.".format(len(home)), [ids["FBLL"], *home]],
        ["FBLL was also the female parent of two DeKalb hybrids. Syngenta’s NP2674 is FBLL recovered from "
         "DK580, and EFX623 is FBLL recovered from DK623.", [ids["FBLL"], *entry]],
        ["{} Syngenta lines trace to FBLL, counting those two. {} of them come through NP2460.".format(
            len(away), len(through)), away],
    ]}


def _iodent(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        """SELECT i.id, i.heterotic_primary='Iodent',
                  MIN(COALESCE(NULLIF(p.application_date,''), NULLIF(p.issue_date,''), p.certification_date))
           FROM inbreds i JOIN protection p ON p.inbred_id=i.id
           WHERE i.pool='NSS' AND i.is_stub=0 GROUP BY i.id"""
    ).fetchall()
    steps = []
    for decade in (1980, 1990, 2000, 2010):
        found = [(r[0], r[1]) for r in rows if (r[2] or "")[:3] == str(decade)[:3]]
        lit = [i for i, iodent in found if iodent]
        steps.append(["{}s: {} of {} Non-Stiff Stalk lines filed for protection are Iodent, {:.0%}.".format(
            decade, len(lit), len(found), len(lit) / max(1, len(found))), lit])
    return {"title": "Iodent through the decades", "steps": steps}


def _tassels(conn: sqlite3.Connection, measured: Measured) -> dict:
    """Pioneer only, so a change is not just another company filing more lines."""
    branches = measured.values.get(("line", "tassel_branches"), {})
    rows = conn.execute(
        """SELECT i.id, i.pool,
                  MIN(COALESCE(NULLIF(p.application_date,''), NULLIF(p.issue_date,''), NULLIF(p.certification_date,'')))
           FROM inbreds i JOIN protection p ON p.inbred_id=i.id
           WHERE i.pool IN ('SS','NSS') AND i.is_stub=0 AND i.germplasm_origin LIKE 'Pioneer%' GROUP BY i.id"""
    ).fetchall()
    steps = []
    for decade in (1990, 2000, 2010, 2020):
        found = {pool: [r[0] for r in rows if r[1] == pool and r[0] in branches and (r[2] or "")[:3] == str(decade)[:3]]
                 for pool in ("SS", "NSS")}
        if not all(found.values()):
            continue
        middle = {pool: median(branches[i] for i in ids) for pool, ids in found.items()}
        steps.append(["{}s: the middle Pioneer Stiff Stalk line has {:.1f} tassel branches and the middle Non-Stiff "
                      "Stalk line {:.1f}, from {} and {} lines with a count on file.".format(
                          decade, middle["SS"], middle["NSS"], len(found["SS"]), len(found["NSS"])),
                      found["SS"] + found["NSS"]])
    return {"title": "Tassels, drifting apart", "steps": steps}


def stories(conn: sqlite3.Connection, measured: Optional[Measured] = None) -> List[dict]:
    factory, conn.row_factory = conn.row_factory, sqlite3.Row
    try:
        ids = dict(conn.execute("SELECT display_name, id FROM inbreds").fetchall())
        return [
            _spread_of_a_hybrid(HybridOrigins.from_conn(conn), ids),
            _fbll(conn, ids), _family_of(conn, ids), _iodent(conn),
            _tassels(conn, measured or Measured.from_conn(conn)),
        ]
    finally:
        conn.row_factory = factory
