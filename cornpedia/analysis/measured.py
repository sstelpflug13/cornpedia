"""One believable value per trait for a line, and where it sits among all lines.

Patents and certificates often print several numbers for one trait: the line, its
check, and repeats in a second patent. ``best_value`` picks one or none.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from typing import Dict, List, NamedTuple, Optional, Tuple

from cornpedia.ingest.patent_tables import COMBINING
from cornpedia.names import OWNERS
from cornpedia.ingest.marks import FROM_PLANTING, IN_HYBRIDS, NOT_RANKED, START_UNCLEAR


class Trait(NamedTuple):
    name: str
    unit: str
    low: float   # lowest and highest believable value for an inbred
    high: float


PLANT = {
    "plant_height": Trait("Plant height", "cm", 100, 330),
    "ear_height": Trait("Ear height", "cm", 20, 160),
    "days_to_pollen": Trait("Days to pollen shed, from emergence", "days", 41, 95),
    "tassel_branches": Trait("Tassel branches", "", 1, 25),
    "leaf_length": Trait("Ear-leaf length", "cm", 40, 115),
    "leaf_width": Trait("Ear-leaf width", "cm", 5, 13),
}
# Companies count from planting or from emergence. Heat units are put on one scale, from emergence,
# which most documents use: TO_EMERGE comes off a count from planting. It is the median of 21
# Pioneer lines filed from 2011 to 2014 whose patent counts from planting and whose certificate
# counts from emergence (147 for pollen, 148 for silk, nine in ten between 134 and 189). No Bayer
# line prints both. For Bayer, the comparison lines of 106 certificates and the parents of 70 lines
# put the gap between about 75 and 130, less surely, so its converted values may run a little low.
# Days are not converted: how long a seedling takes to emerge depends on the spring.
TO_EMERGE = 147
CONVERTED = ("gdu_silk", "gdu_pollen")
PLANTED, UNKNOWN = "_planted", "_unclear"
FLOWERING = {
    "gdu_silk": Trait("GDU to silk, from emergence", "GDU", 900, 1800),
    "gdu_pollen": Trait("GDU to pollen shed, from emergence", "GDU", 900, 1800),
    "days_to_silk": Trait("Days to silk, from emergence", "days", 41, 80),
    "days_to_silk" + PLANTED: Trait("Days to silk, from planting", "days", 45, 99),
    "days_to_pollen" + PLANTED: Trait("Days to pollen shed, from planting", "days", 45, 99),
}
# Shown on a line's own page and nowhere else, as nothing can be compared with them.
SAME_COUNT = 20
UNPLACED_COUNTS = {
    code + UNKNOWN: Trait(name + ", start of count unclear", unit, *((900, 1950) if unit == "GDU" else (45, 99)))
    for code, name, unit in (("gdu_silk", "GDU to silk", "GDU"), ("gdu_pollen", "GDU to pollen shed", "GDU"),
                             ("days_to_silk", "Days to silk", "days"), ("days_to_pollen", "Days to pollen shed", "days"))
}
# Tassel and peduncle length are left out: patents and certificates measure them from different points.
SHAPE = {
    "internode_length": Trait("Top ear internode", "cm", 6, 26),
    "tassel_spike_length": Trait("Tassel central spike", "cm", 8, 40),
    "shank_length": Trait("Shank length", "cm", 2, 30),
    "husk_leaf_length": Trait("Husk leaf length", "cm", 8, 32),
    "kernel_length": Trait("Kernel length", "mm", 7, 15),
    "kernel_width": Trait("Kernel width", "mm", 5, 11.5),
    "kernel_thickness": Trait("Kernel thickness", "mm", 3, 8),
}
EAR = {
    "ear_length": Trait("Ear length", "cm", 8, 25),
    "ear_diameter": Trait("Ear diameter", "cm", 2.5, 6),
    "kernel_rows": Trait("Kernel rows", "", 8, 24),
    "kernels_per_row": Trait("Kernels per row", "", 12, 45),
    "ear_weight": Trait("Ear weight", "g", 40, 250),
    "kernel_weight_100": Trait("100-kernel weight", "g", 12, 50),
    "cob_diameter": Trait("Cob diameter", "cm", 1.5, 4),
}
DISEASE = {
    code: Trait(name, "", 1, 9) for code, name in (
        ("nlb", "Northern leaf blight"), ("slb", "Southern leaf blight"),
        ("gls", "Gray leaf spot"), ("goss_wilt", "Goss's wilt"),
        ("stewarts_wilt", "Stewart's wilt"), ("eyespot", "Eyespot"),
        ("common_rust", "Common rust"), ("southern_rust", "Southern rust"),
        ("common_smut", "Common smut"), ("cln", "Corn lethal necrosis"),
        ("anthracnose", "Anthracnose"), ("diplodia", "Diplodia ear rot"),
        ("fusarium_ear_rot", "Fusarium ear rot"), ("gibberella_ear_rot", "Gibberella ear rot"),
        ("aspergillus_ear_rot", "Aspergillus ear rot"), ("ecb", "European corn borer"),
    )
}
HYBRID = {
    "yield": Trait("Grain yield", "bu/ac", 60, 300),
    "moisture": Trait("Harvest moisture", "%", 10, 40),
    "test_weight": Trait("Test weight", "lb/bu", 50, 64),
    "plant_height": Trait("Plant height", "cm", 200, 360),
    "ear_height": Trait("Ear height", "cm", 80, 180),
    "goss_wilt": Trait("Goss's wilt rating", "of 9", 1, 9),
    "slb": Trait("Southern leaf blight rating", "of 9", 1, 9),
    "head_smut": Trait("Plants free of head smut", "%", 50, 100),
}
ABILITY = {
    "gca_yield": Trait("Yield", "bu/ac", -60, 60),
    "gca_moisture": Trait("Moisture", "points", -8, 8),
    "gca_test_weight": Trait("Test weight", "lb/bu", -8, 8),
}
PLACES = {IN_HYBRIDS: ("hybrid", HYBRID), COMBINING: ("ability", ABILITY)}
GROUPS = (("Plant", PLANT), ("Flowering", FLOWERING), ("Ear and kernel", EAR), ("Finer measurements", SHAPE),
          ("Disease and insect ratings", DISEASE))


def best_value(found: List[Tuple[float, str]]) -> Optional[float]:
    """The value that is repeated most or stands alone, else the certificate's, else none."""
    if not found:
        return None
    (value, times), *others = Counter(v for v, _ in found).most_common()
    if not others or others[0][1] < times:
        return value
    certificate = {v for v, source in found if source == "pvp"}
    return certificate.pop() if len(certificate) == 1 else None


def far_apart(code: str, one: float, other: float, p5: float, p95: float) -> bool:
    """Two trials of one line rarely differ by more than half the range of the middle 90% of lines."""
    return abs(one - other) >= (4 if code in DISEASE else 0.5 * (p95 - p5))


class Measured:
    """Every line's picked values, held in memory. Build once per database."""

    def __init__(self, rows, planting_firm=frozenset()):
        """``planting_firm`` holds the lines whose company counted from planting under the printed
        words "from emergence": Bayer's, by their heat units a day and beside their relatives."""
        raw, converted = defaultdict(list), defaultdict(list)
        source, printed = {}, {}
        for iid, code, value, unit, environment, kind, ref, against in rows:
            shift = 0
            if environment == FROM_PLANTING or environment == START_UNCLEAR and iid in planting_firm:
                if code in CONVERTED:
                    shift = TO_EMERGE
                else:
                    code += PLANTED
            elif environment == START_UNCLEAR:
                code += UNKNOWN
            elif environment in NOT_RANKED:
                continue
            place, table = PLACES.get(environment, ("line", {}))
            table = table or next((t for _, t in GROUPS if code in t), UNPLACED_COUNTS)
            trait = table.get(code)
            if trait is None or unit in ("in", "%") and trait.unit not in ("%", "points"):
                continue
            asis, value = value, value - shift
            if trait.low <= value <= trait.high:
                (converted if shift else raw)[place, code, iid].append((value, kind))
                source.setdefault((place, code, iid, value), (kind, ref, against))
                if shift:
                    printed[code, iid, value] = {"value": asis, "worked_out": environment == START_UNCLEAR}
        for key, found in converted.items():
            own = raw.get(key)
            if own is None:
                raw[key] = found
            elif any(abs(v + TO_EMERGE - w) < SAME_COUNT for v, _ in found for w, _ in own):
                del raw[key]  # one count printed under both names, so its start is not known
            else:
                own += [(v, kind) for v, kind in found if kind not in {k for _, k in own}]
        self.values: Dict[Tuple[str, str], Dict[int, float]] = defaultdict(dict)
        self._source = {}
        self._other = {}
        self._printed = {}
        for (place, code, iid), found in raw.items():
            value = best_value([f for f in found if (code, iid, f[0]) not in printed] or found)
            sides = {kind: best_value([f for f in found if f[1] == kind]) for kind in ("patent", "pvp")}
            for kind, side in sides.items():
                if place == "line" and side is not None and value is not None and abs(side - value) > 0.01 * abs(value):
                    self._other[code, iid] = (side, *source[place, code, iid, side][:2], printed.get((code, iid, side)))
            if value is not None:
                self.values[place, code][iid] = value
                self._source[place, code, iid] = source[place, code, iid, value]
                self._printed[place, code, iid] = printed.get((code, iid, value))
        self._sorted = {k: sorted(v.values()) for k, v in self.values.items()}

    @classmethod
    def from_conn(cls, conn: sqlite3.Connection) -> "Measured":
        return cls((tuple(r) for r in conn.execute(
            """SELECT inbred_id, trait_code, value_num, unit, environment,
                      CASE WHEN source_kind LIKE '%pvp%' THEN 'pvp' ELSE 'patent' END, source_ref, comparator
               FROM traits WHERE inbred_id IS NOT NULL AND value_num IS NOT NULL"""
        )), {iid for iid, origin in conn.execute("SELECT id, germplasm_origin FROM inbreds WHERE germplasm_origin IS NOT NULL")
            if any(name in origin for name in OWNERS["Bayer"])})

    def _records(self, iid: int, place: str, table: Dict[str, Trait]) -> List[dict]:
        out = []
        for code, trait in table.items():
            value = self.values.get((place, code), {}).get(iid)
            if value is None:
                continue
            ranked = self._sorted[place, code]
            below = (bisect_left(ranked, value) + bisect_right(ranked, value)) / 2
            n = len(ranked)
            kind, ref, against = self._source[place, code, iid]
            p5, p95 = ranked[int(0.05 * (n - 1))], ranked[int(0.95 * (n - 1))]
            other = self._other.get((code, iid)) if place == "line" else None
            out.append({
                "code": code, "name": trait.name, "unit": trait.unit, "value": value,
                "p5": p5, "median": ranked[n // 2], "p95": p95,
                "percentile": below / n, "n_lines": n, "kind": kind, "ref": ref, "against": against,
                "printed": self._printed[place, code, iid],
                "other": other and {
                    "value": other[0], "kind": other[1], "ref": other[2], "unit": trait.unit, "printed": other[3],
                    "far_apart": far_apart(code, value, other[0], p5, p95),
                },
            })
        return out

    def profile(self, iid: int) -> Dict[str, List[dict]]:
        """The line's own values by group, empty groups left out."""
        found = {title: self._records(iid, "line", {**table, **UNPLACED_COUNTS} if table is FLOWERING else table)
                 for title, table in GROUPS}
        return {title: records for title, records in found.items() if records}

    def in_hybrids(self, iid: int) -> List[dict]:
        """Averages of test hybrids made with the line."""
        return self._records(iid, "hybrid", HYBRID)

    def combining_ability(self, iid: int) -> List[dict]:
        """What the line adds to its hybrids, as its own patent works it out."""
        return self._records(iid, "ability", ABILITY)
