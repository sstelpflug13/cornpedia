"""Hybrids of a patented inbred line in the trial tables of the line's own patent.

KWS and Limagrain print yield, moisture and their ratio, so a row proves
itself. Bayer prints a named hybrid of the line against named hybrids, with the
deviation. Checks called only "Control Hybrid 1" are kept under that name: the
same words in another patent do not mean the same hybrid.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict, List, NamedTuple, Sequence

from cornpedia.ingest.hybrid_tables import BAYER, common, hybrid_name, selected_table
from cornpedia.ingest.patent_tables import hybrid_trials


class Row(NamedTuple):
    trial: str
    entry: str
    own: bool       # a hybrid of the patented line
    named: bool     # the hybrid can be recognised outside this patent
    trait: str
    value: float
    unit: str
    reps: int


def placed(text: str) -> List[list]:
    """Words of a plain page with the column they start in, as the table readers expect."""
    return [[[m.start() * 10, len(m.group()) * 10, 0, 96, m.group()] for m in re.finditer(r"\S+", line)]
            for line in text.split("\n") if line.strip()]


def _label(printed: str, line: str) -> tuple:
    printed = printed.strip()
    if re.search(r"(?i)hyb", printed):
        digit = re.search(r"(\d{1,2})\W*$", printed)
        own = bool(re.search(r"xper|perim|mental|\bt?al Hyb", printed))
        return ("Experimental hybrid " if own else "Control hybrid ") + (digit.group(1) if digit else "?"), own, False
    # A line number from the margin can stick to the name.
    name = hybrid_name(re.sub(r"^\d{1,2}(?=(?:DKC|P[O0-9]{4}))", "", printed))
    return name, line.upper() in printed.upper(), True


def ratio_trials(readings: Sequence[str], line: str) -> List[Row]:
    votes: Dict[tuple, Counter] = {}
    for text in readings:
        for trial in hybrid_trials(text):
            if not trial["year"] or not trial["reps"]:
                continue
            for printed, grain, water, weight in trial["rows"]:
                entry, own, named = _label(printed, line)
                key = trial["year"], trial["reps"], grain, water
                votes.setdefault(key, Counter())[(entry, own, named, weight)] += 1
    rows = []
    for (year, reps, grain, water), seen in votes.items():
        (entry, own, named, _), _count = seen.most_common(1)[0]
        if entry.endswith("?") or len(entry) < 4:
            continue
        weights = Counter()
        for (_, _, _, weight), n in seen.items():
            weights[weight] += n
        trial = f"{year}, {reps} reps"
        rows += [Row(trial, entry, own, named, "yield", grain, "bu/ac", reps),
                 Row(trial, entry, own, named, "moisture", water, "%", reps)]
        weight, n = weights.most_common(1)[0]
        if n >= 2:
            rows.append(Row(trial, entry, own, named, "test_weight", weight, "lb/bu", reps))
    return rows


def deviation_trials(readings: Sequence[str]) -> List[Row]:
    found = {}
    for text in readings:
        own = re.search(r"Comparative Data for (CH[O0-9]+)", text)
        if not own:
            continue
        for r in selected_table(placed(text), hybrid_name(own.group(1))):
            trait, unit, how = BAYER[r.code]
            found.setdefault((r.table, r.entry, trait), Row(
                "beside " + r.table, r.entry, r.own, True, trait, common(r.code, how, r.printed), unit, 0))
    return list(found.values())


def testcross(readings: Sequence[str], line: str) -> List[Row]:
    return ratio_trials(readings, line) or deviation_trials(readings)
