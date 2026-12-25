"""Traits seen through families: a line beside its parents, what a parent passes on, look-alikes.

Every number comes from the line's own patent or certificate, so two lines were rarely grown in
the same trial. Nothing here is a prediction.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from math import sqrt
from statistics import mean, stdev
from typing import Dict, List, Optional

import numpy as np

from cornpedia.analysis.measured import EAR, PLANT, Measured, Trait

FREE = {"off-patent", "ex-pvp", "never-protected"}
MATURITY = Trait("Relative maturity", "days", 60, 140)
TRAITS: Dict[str, Trait] = {"maturity_rm": MATURITY, **PLANT, **EAR}
# Split at random in two, a parent's progeny agree with each other in these traits (correlation
# 0.47 to 0.73, company, pool and period taken out). Kernels per row, ear height, tassel branches and
# kernel weight agree less (0.09 to 0.42), and maturity is chosen by the breeder.
PASSED_ON = ("plant_height", "days_to_pollen", "leaf_length", "leaf_width", "ear_length", "ear_diameter",
             "kernel_rows", "ear_weight", "cob_diameter")
MIN_PROGENY = 5
MIN_PEERS = 10       # lines of the same company, pool and five years needed to say what is usual
CLEAR = 3.0          # standard errors from zero before a difference is called one
MIN_SHARED = 5       # traits two lines must both have before they are compared
RM_WINDOW = 5
MARGIN = 0.5         # standard deviations beyond a parent before a line counts as outside both


def firm(origin: Optional[str]) -> str:
    """"Pioneer / Corteva" and "Pioneer" bred the same lines."""
    return (origin or "").split(" / ")[0]


class Families:
    """Built once per database (~0.1 s) and kept in memory."""

    def __init__(self, lines: List[dict], filed: Dict[int, str], measured: Measured):
        self.lines = {r["id"]: r for r in lines}
        self.values = {code: measured.values.get(("line", code), {}) for code in TRAITS if code != "maturity_rm"}
        self.values["maturity_rm"] = {i: r["maturity_rm"] for i, r in self.lines.items() if r["maturity_rm"]}
        self.progeny = defaultdict(set)
        for i, r in self.lines.items():
            for parent in (r["female_parent_id"], r["male_parent_id"]):
                if parent and parent != i:
                    self.progeny[parent].add(i)
        self._peer = {
            i: (firm(r["germplasm_origin"]), r["pool"], int(filed[i][:4]) // 5)
            for i, r in self.lines.items() if filed.get(i) and r["pool"] in ("SS", "NSS")
        }
        # Maturity is a rating the breeder assigns, so it is taken as it stands.
        self._margin = {code: MARGIN * stdev(of.values()) if code != "maturity_rm" and len(of) > 1 else 0.0
                        for code, of in self.values.items()}
        self._usual = {code: self._totals(code) for code in PASSED_ON}
        self._grid()

    @classmethod
    def from_conn(cls, conn: sqlite3.Connection, measured: Optional[Measured] = None) -> "Families":
        cursor = conn.execute(
            """SELECT id, display_name, slug, pool, germplasm_origin, protection_status, maturity_rm,
                      female_parent_id, male_parent_id, is_stub, IFNULL(g2f_context, 0) AS g2f_context
               FROM inbreds""")
        names = [c[0] for c in cursor.description]
        lines = [dict(zip(names, row)) for row in cursor]
        filed = {row[0]: row[1] for row in conn.execute(
            """SELECT inbred_id, MIN(COALESCE(NULLIF(application_date,''), NULLIF(issue_date,''),
                                             NULLIF(certification_date,'')))
               FROM protection WHERE inbred_id IS NOT NULL GROUP BY inbred_id""")}
        return cls(lines, filed, measured or Measured.from_conn(conn))

    def beside_parents(self, iid: int) -> List[dict]:
        """Each trait on file for the line and both of its parents.

        About two values in three fall outside both parents, which trial differences alone can
        cause, so a line is only called above or below them when it is well clear.
        """
        line = self.lines[iid]
        female, male = line["female_parent_id"], line["male_parent_id"]
        if not female or not male or female == male:
            return []
        out = []
        for code, trait in TRAITS.items():
            value, a, b = (self.values[code].get(i) for i in (iid, female, male))
            if None in (value, a, b):
                continue
            slack = self._margin[code]
            place = ("Above both" if value > max(a, b) + slack else "Below both" if value < min(a, b) - slack
                     else "Between" if min(a, b) <= value <= max(a, b) else "Near")
            out.append({"code": code, "name": trait.name, "unit": trait.unit,
                        "value": value, "female": a, "male": b, "place": place})
        return out

    def _totals(self, code: str) -> dict:
        totals = defaultdict(lambda: [0.0, 0])
        for i, value in self.values[code].items():
            if i in self._peer:
                total = totals[self._peer[i]]
                total[0] += value
                total[1] += 1
        return totals

    def _shift(self, code: str, iid: int) -> Optional[float]:
        """How far a line is from the average of the others its company filed in its pool and years."""
        value, peer = self.values[code].get(iid), self._peer.get(iid)
        if value is None or peer is None:
            return None
        total, n = self._usual[code][peer]
        return value - (total - value) / (n - 1) if n > MIN_PEERS else None

    def passes_on(self, iid: int) -> List[dict]:
        """How a parent's progeny differ from their peers, the clearest differences first."""
        out = []
        for code in PASSED_ON:
            shifts = [s for s in (self._shift(code, child) for child in self.progeny.get(iid, ())) if s is not None]
            if len(shifts) < MIN_PROGENY:
                continue
            shift, error = mean(shifts), stdev(shifts) / sqrt(len(shifts))
            out.append({"code": code, "name": TRAITS[code].name, "unit": TRAITS[code].unit, "shift": shift,
                        "n": len(shifts), "clear": abs(shift) > CLEAR * error,
                        "strength": abs(shift) / error if error else 0.0})
        return sorted(out, key=lambda r: (not r["clear"], -r["strength"]))

    def _grid(self) -> None:
        """Lines by traits, each trait in its own standard deviations."""
        codes = list(TRAITS)
        ids = [i for i, r in self.lines.items()
               if not r["is_stub"] and not r["g2f_context"] and r["pool"] in ("SS", "NSS")
               and r["maturity_rm"] and sum(i in self.values[c] for c in codes[1:]) >= MIN_SHARED]
        grid = np.array([[self.values[c].get(i, np.nan) for c in codes] for i in ids], dtype=float).reshape(-1, len(codes))
        self._ids, self._row = ids, {i: k for k, i in enumerate(ids)}
        self._scaled = grid
        if len(ids) > 1:
            spread = np.nanstd(grid, axis=0)
            self._scaled = (grid - np.nanmean(grid, axis=0)) / np.where(spread > 0, spread, 1)
        self._pool = np.array([self.lines[i]["pool"] for i in ids])
        self._free = np.array([self.lines[i]["protection_status"] in FREE for i in ids], dtype=bool)

    def can_match(self, iid: int) -> bool:
        return iid in self._row

    def similar(self, iid: int, free_only: bool = False, limit: int = 6, closest: float = 0.9) -> List[dict]:
        """The lines nearest in recorded traits, same pool and within 5 days of maturity.

        ``closest`` keeps only lines nearer than that share of all comparable lines.
        """
        k = self._row.get(iid)
        if k is None:
            return []
        gap = self._scaled - self._scaled[k]
        both = ~np.isnan(gap)
        shared = both[:, 1:].sum(axis=1)
        comparable = (shared >= MIN_SHARED) & (self._pool == self._pool[k])
        comparable[k] = False
        if not comparable.any():
            return []
        distance = np.sqrt(np.where(both, gap, 0) ** 2 @ np.ones(gap.shape[1]) / both.sum(axis=1))
        ranked = np.sort(distance[comparable])
        maturity = np.array([self.values["maturity_rm"][i] for i in self._ids])
        wanted = comparable & (np.abs(maturity - maturity[k]) <= RM_WINDOW)
        if free_only:
            wanted &= self._free
        codes, out = list(TRAITS), []
        for j in sorted(np.flatnonzero(wanted), key=lambda j: distance[j]):
            nearer = 1 - np.searchsorted(ranked, distance[j]) / len(ranked)
            if len(out) == limit or nearer < closest:
                break
            widest = int(np.nanargmax(np.abs(gap[j])))
            code, other = codes[widest], self._ids[j]
            out.append({"id": other, "line": self.lines[other], "shared": int(shared[j]), "nearer_than": float(nearer),
                        "trait": TRAITS[code],
                        "difference": self.values[code][other] - self.values[code][iid]})
        return out
