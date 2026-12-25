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
from cornpedia.ingest.inches import UNIT_UNCLEAR
from cornpedia.ingest.trait_repair import FROM_PLANTING, IN_HYBRIDS


class Trait(NamedTuple):
    name: str
    unit: str
    low: float   # lowest and highest believable value for an inbred
    high: float


PLANT = {
    "plant_height": Trait("Plant height", "cm", 100, 330),
    "ear_height": Trait("Ear height", "cm", 20, 160),
    "days_to_pollen": Trait("Days to pollen shed", "days", 41, 95),
    "tassel_branches": Trait("Tassel branches", "", 1, 25),
    "leaf_length": Trait("Ear-leaf length", "cm", 40, 115),
    "leaf_width": Trait("Ear-leaf width", "cm", 5, 13),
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
GROUPS = (("Plant", PLANT), ("Ear and kernel", EAR), ("Disease and insect ratings", DISEASE))


def best_value(found: List[Tuple[float, str]]) -> Optional[float]:
    """The value that is repeated most or stands alone, else the certificate's, else none."""
    if not found:
        return None
    (value, times), *others = Counter(v for v, _ in found).most_common()
    if not others or others[0][1] < times:
        return value
    certificate = {v for v, source in found if source == "pvp"}
    return certificate.pop() if len(certificate) == 1 else None


class Measured:
    """Every line's picked values, held in memory. Build once per database."""

    def __init__(self, rows):
        raw = defaultdict(list)
        source = {}
        for iid, code, value, unit, environment, kind, ref, against in rows:
            if environment in (FROM_PLANTING, UNIT_UNCLEAR):
                continue  # a week or two longer than the counts from emergence it would be ranked with
            place, table = PLACES.get(environment, ("line", {}))
            table = table or next((t for _, t in GROUPS if code in t), {})
            trait = table.get(code)
            if trait is None or unit in ("in", "%") and trait.unit not in ("%", "points"):
                continue
            if trait.low <= value <= trait.high:
                raw[place, code, iid].append((value, kind))
                source.setdefault((place, code, iid, value), (kind, ref, against))
        self.values: Dict[Tuple[str, str], Dict[int, float]] = defaultdict(dict)
        self._source = {}
        for (place, code, iid), found in raw.items():
            value = best_value(found)
            if value is not None:
                self.values[place, code][iid] = value
                self._source[place, code, iid] = source[place, code, iid, value]
        self._sorted = {k: sorted(v.values()) for k, v in self.values.items()}

    @classmethod
    def from_conn(cls, conn: sqlite3.Connection) -> "Measured":
        return cls(tuple(r) for r in conn.execute(
            """SELECT inbred_id, trait_code, value_num, unit, environment,
                      CASE WHEN source_kind LIKE '%pvp%' THEN 'pvp' ELSE 'patent' END, source_ref, comparator
               FROM traits WHERE inbred_id IS NOT NULL AND value_num IS NOT NULL"""
        ))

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
            out.append({
                "code": code, "name": trait.name, "unit": trait.unit, "value": value,
                "p5": ranked[int(0.05 * (n - 1))], "median": ranked[n // 2],
                "p95": ranked[int(0.95 * (n - 1))],
                "percentile": below / n, "n_lines": n, "kind": kind, "ref": ref, "against": against,
            })
        return out

    def profile(self, iid: int) -> Dict[str, List[dict]]:
        """The line's own values by group, empty groups left out."""
        found = {title: self._records(iid, "line", table) for title, table in GROUPS}
        return {title: records for title, records in found.items() if records}

    def in_hybrids(self, iid: int) -> List[dict]:
        """Averages of test hybrids made with the line."""
        return self._records(iid, "hybrid", HYBRID)

    def combining_ability(self, iid: int) -> List[dict]:
        """What the line adds to its hybrids, as its own patent works it out."""
        return self._records(iid, "ability", ABILITY)
