"""Name the hybrids that a patent leaves unnamed, by finding the same trial in another patent.

Pioneer printed one set of trials in several patents: as "hybrid containing PH8CW"
beside check 33T56 in one line's patent, as "hybrid containing PH6WA" in the other
line's, and under its sold name 34D71 in the hybrid's own. When the means of both
hybrids are equal trait after trait, all three tables show one hybrid, and its
parents are PH8CW and PH6WA.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

LEAST = 3.0  # equal traits for one hybrid, a rating counting half
EQUAL = 0.7  # share of the comparable traits that must be equal; nearly every pair found has all or none
_SCORES = {"stay_green", "gls", "nlb", "dropped_ears"}


class Table(NamedTuple):
    """One hybrid beside one check, as a patent prints them."""
    patent: str
    comparison: str
    hybrid: str
    check: str
    values: Dict[str, Tuple[float, float]]  # trait: the hybrid's mean, the check's


def is_unnamed(hybrid: str) -> bool:
    return hybrid.startswith("Hybrid with ")


def line_in(hybrid: str) -> str:
    """PH123 in "Hybrid with PH123 (2)"."""
    return re.sub(r" \(\d+\)$", "", hybrid[len("Hybrid with "):])


def _alike(a: Table, b: Table) -> Tuple[float, float]:
    """Weight of the traits where both hybrids agree, and of those where the check does."""
    same = of = 0.0
    for trait in a.values.keys() & b.values.keys():
        (x1, y1), (x2, y2) = a.values[trait], b.values[trait]
        if y1 != y2 or not x1:
            continue
        weight = 0.5 if trait in _SCORES else 1.0
        of += weight
        same += weight * (x1 == x2)
    return same, of


def matches(tables: Sequence[Table]) -> List[Tuple[int, int]]:
    """Pairs of tables, from different patents, that show one hybrid beside one check in the same trials."""
    where = defaultdict(list)
    for i, t in enumerate(tables):
        for trait, (x, y) in t.values.items():
            if x and y:
                where[t.check, trait, x, y].append(i)
    shared: Counter = Counter()
    for found in where.values():
        shared.update((i, j) for i in found for j in found if tables[i].patent < tables[j].patent)
    out = []
    for (i, j), n in shared.items():
        if n >= LEAST and tables[i].hybrid != tables[j].hybrid:
            same, of = _alike(tables[i], tables[j])
            if same >= LEAST and same >= EQUAL * of:
                out.append((i, j))
    return out


class Identity(NamedTuple):
    sold: Optional[str]        # the name it was sold or patented under, if a table shows it
    lines: FrozenSet[str]      # inbreds the tables name as its parents, one or two


def identities(tables: Sequence[Table]) -> Tuple[Dict[Tuple[str, str], Identity], Dict[str, FrozenSet[str]]]:
    """What each unnamed hybrid's table shows, by (patent, comparison), and the parents found for each sold hybrid.

    Groups that would give a hybrid three parents or two sold names contradict themselves and are dropped.
    """
    up: Dict[int, int] = {}

    def top(i: int) -> int:
        up.setdefault(i, i)
        while up[i] != i:
            i = up[i]
        return i

    for i, j in matches(tables):
        up[top(i)] = top(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in list(up):
        groups[top(i)].append(i)
    unnamed: Dict[Tuple[str, str], Set[Identity]] = defaultdict(set)
    parents: Dict[str, Set[str]] = defaultdict(set)
    for members in groups.values():
        shown = {tables[i].hybrid for i in members}
        crosses = {frozenset(h.split(" x ")) for h in shown if " x " in h}
        lines = frozenset({line_in(h) for h in shown if is_unnamed(h)}.union(*crosses))
        sold = {h for h in shown if not is_unnamed(h) and " x " not in h}
        if not lines or len(lines) > 2 or len(sold) > 1:
            continue
        found = Identity(next(iter(sold), None), lines)
        for i in members:
            if is_unnamed(tables[i].hybrid):
                unnamed[tables[i].patent, tables[i].comparison].add(found)
        if found.sold:
            parents[found.sold] |= lines
    return ({k: next(iter(v)) for k, v in unnamed.items() if len(v) == 1},
            {h: frozenset(p) for h, p in parents.items() if len(p) <= 2})


def name_hybrids(rows: Sequence[dict], traits: Sequence[str]) -> Tuple[List[dict], Dict[str, FrozenSet[str]]]:
    """Trial rows with every unnamed hybrid that can be told given its name, and the parents found for sold hybrids.

    It becomes the sold hybrid, or "PH6CF x PH4CV" when only its parents are known. A hybrid keeps one label
    throughout its patent, so what one of its tables shows holds for the others.
    """
    unnamed, parents = identities(tables_of(rows, traits))
    labels: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    for r in rows:
        found = unnamed.get((r["patent"], r["comparison"]))
        if found and is_unnamed(r["hybrid"]):
            name = found.sold or (" x ".join(sorted(found.lines, key=lambda n: (n != r["subject"], n))) if len(found.lines) == 2 else "")
            if name:
                labels[r["patent"], r["hybrid"]].add(name)
    sure = {k: next(iter(v)) for k, v in labels.items() if len(v) == 1}
    return [{**r, "hybrid": sure.get((r["patent"], r["hybrid"]), r["hybrid"])} for r in rows], parents


def tables_of(rows: Iterable[dict], traits: Sequence[str]) -> List[Table]:
    """Both ways round, since the check of one patent is the subject of another."""
    together = defaultdict(list)
    for r in rows:
        together[r["patent"], r["comparison"]].append(r)
    out = []
    for (patent, comparison), pair in together.items():
        if len(pair) != 2:
            continue
        for a, b in (pair, pair[::-1]):
            if is_unnamed(b["hybrid"]):
                continue
            out.append(Table(patent, comparison, a["hybrid"], b["hybrid"], {
                t: (float(a[t]), float(b[t])) for t in traits if a.get(t) not in ("", None) and b.get(t) not in ("", None)}))
    return out
