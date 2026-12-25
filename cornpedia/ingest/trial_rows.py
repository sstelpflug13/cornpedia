"""One line per hybrid in a comparison, from every kind of trial table, as kept in data/curated/hybrid_trials.csv."""

from __future__ import annotations

import re
from collections import defaultdict
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence

from cornpedia.ingest.hybrid_tables import Trial
from cornpedia.ingest.testcross import Row

# Trait: name on the page, unit, and whether a higher value is better (None where it is neither).
TRAITS = {
    "yield": ("Yield", "bu/ac", True), "moisture": ("Harvest moisture", "%", None),
    "yield_per_moisture": ("Yield per point of moisture", "bu/ac per %", True), "test_weight": ("Test weight", "lb/bu", True),
    "stalk_lodging": ("Stalk lodging", "%", False), "late_stalk_lodging": ("Late stalk lodging", "%", False),
    "root_lodging": ("Root lodging", "%", False), "early_root_lodging": ("Early root lodging", "%", False),
    "brittle_snap": ("Brittle snap", "%", False), "dropped_ears": ("Dropped ears", "%", False),
    "barren_plants": ("Barren plants", "%", False), "push_test": ("Push test lodging", "%", False),
    "stay_green_percent": ("Stay green", "%", True),
    "plant_height": ("Plant height", "cm", None), "ear_height": ("Ear height", "cm", None),
    "gdu_pollen": ("GDU to pollen shed", "GDU", None), "gdu_silk": ("GDU to silk", "GDU", None),
    "stay_green": ("Stay green", "1-9, 9 best", True), "seedling_vigor": ("Seedling vigor", "1-9, 9 best", True),
    "emergence": ("Emergence", "1-9, 9 best", True), "husk_cover": ("Husk cover", "1-9, 9 best", True),
    "gls": ("Gray leaf spot", "1-9, 9 best", True), "nlb": ("Northern leaf blight", "1-9, 9 best", True),
    "slb": ("Southern leaf blight", "1-9, 9 best", True), "goss_wilt": ("Goss's wilt", "1-9, 9 best", True),
    "stewarts_wilt": ("Stewart's wilt", "1-9, 9 best", True), "anthracnose": ("Anthracnose stalk rot", "1-9, 9 best", True),
    "fusarium_ear_rot": ("Fusarium ear rot", "1-9, 9 best", True),
    "gibberella_ear_rot": ("Gibberella ear rot", "1-9, 9 best", True),
    "gibberella_stalk_rot": ("Gibberella stalk rot", "1-9, 9 best", True), "diplodia": ("Diplodia ear rot", "1-9, 9 best", True),
    "common_rust": ("Common rust", "1-9, 9 best", True), "southern_rust": ("Southern rust", "1-9, 9 best", True),
    "eyespot": ("Eyespot", "1-9, 9 best", True), "ecb": ("European corn borer", "1-9, 9 best", True),
    "head_smut": ("Free of head smut", "%", True),
    "silage_yield": ("Silage yield", "tons/ac", True), "silage_moisture": ("Silage moisture", "%", None),
    "silage_starch": ("Silage starch", "%", True), "silage_protein": ("Silage protein", "%", True),
}
FIELDS = ("source", "patent", "subject", "comparison", "hybrid", "own", "named", "locations", *TRAITS)

_NAMES = {
    "Bayer": r"(DKC\d\d-\d\d|DK[A-Z]*\d{3}|(?!DK)[A-Z]{2}\d{4,6}|[A-Z0-9]+ x [A-Z0-9]+)\w*",
    "Pioneer": r"(3\d{3}|3\d[A-Z]\d\d|P\d{4}|X\w{5,8})[A-Z]{0,5}\d?|PH\w+ x PH\w+",
}
_FAMILY = (("Bayer", r"dekalb|holden|asgrow|monsanto|bayer"), ("Pioneer", r"pioneer"), ("Mycogen", r"mycogen|dow|agrigenetics|corteva"),
           ("Syngenta", r"ciba|golden harvest|garst|northrup|novartis|syngenta|zeneca"))


def family(company: Optional[str]) -> str:
    """The company group a patent belongs to; others keep their own name."""
    for name, pattern in _FAMILY:
        if re.search(pattern, (company or "").lower()):
            return name
    return company or "?"


def check_name(name: str, company: str) -> str:
    """A check hybrid's name, or nothing when it cannot be a hybrid of that company's checks."""
    name = re.sub(r"^DKC(\d\d)-(?:\1-)?(\d\d)", r"DKC\1-\2", name)
    pattern = _NAMES.get(company)
    return name if not pattern or re.fullmatch(pattern, name) else ""


def _lines(source: str, patent: str, subject: str, cells: Iterable[tuple]) -> List[dict]:
    rows: Dict[tuple, dict] = {}
    for comparison, hybrid, own, named, locations, trait, value in cells:
        row = rows.setdefault((comparison, hybrid), {
            "source": source, "patent": patent, "subject": subject, "comparison": comparison, "hybrid": hybrid,
            "own": int(own), "named": int(named), "locations": ""})
        row.setdefault(trait, "%g" % value)
        if locations and locations > (row["locations"] or 0):
            row["locations"] = locations
    _drop_odd_weights(rows)
    beside = defaultdict(int)
    for comparison, _ in rows:
        beside[comparison] += 1
    return [r for (comparison, _), r in rows.items() if beside[comparison] > 1]  # a value alone compares with nothing


def _drop_odd_weights(rows: Dict[tuple, dict]) -> None:
    """Hybrids in one trial differ by a few pounds of test weight; a 63 among 54s is a misread 53, which no arithmetic shows."""
    groups = defaultdict(list)
    for (comparison, _), row in rows.items():
        if "test_weight" in row:
            groups[comparison].append(row)
    for group in groups.values():
        middle = median(float(r["test_weight"]) for r in group)
        for row in [r for r in group if abs(float(r["test_weight"]) - middle) > (4 if len(group) > 2 else 3.5)]:
            del row["test_weight"]


def from_hybrid_patent(patent: str, name: str, company: str, trials: Sequence[Trial]) -> List[dict]:
    cells = []
    for t in trials:
        hybrid = name if t.own else check_name(t.entry, company)
        if hybrid and t.trait in TRAITS:
            cells.append((f"{t.layout} {t.block}", hybrid, t.own, True, t.locations, t.trait, t.value))
    return _lines("hybrid patent", patent, name, cells)


def from_inbred_patent(patent: str, line: str, company: str, rows: Sequence[Row]) -> List[dict]:
    cells = []
    for r in rows:
        hybrid = check_name(r.entry, company) if r.named and not r.own else r.entry
        if hybrid and r.trait in TRAITS:
            cells.append((r.trial, hybrid, r.own, r.named, r.reps, r.trait, r.value))
    return _lines("inbred patent", patent, line, cells)
