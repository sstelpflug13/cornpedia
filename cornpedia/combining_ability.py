"""General combining ability of inbred lines: how the hybrids of a line do, whoever the other parent is.

A hybrid is taken as the sum of what its two parents bring and a rest of its own.
Only differences inside a printed comparison count, as every comparison has its own
fields and year. A parent that the patent does not name is an unknown draw from the
company's lines, so its hybrid says less about the line that is named.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, Hashable, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

SMALLEST = 10    # lines in a connected group before it is estimated
# Variance between lines, and of a cross beyond its parents, over that of the error; the likeliest pair is used.
RATIOS = [(a, b) for a in (1.0, 3.0, 6.0) for b in (0.3, 1.5, 4.0)]


class Seen(NamedTuple):
    comparison: Hashable        # the hybrids in it stood side by side
    entry: str                  # the hybrid, or a line whose mean over the same testers is printed
    parents: Tuple[str, ...]    # those that are named: two, one or none
    value: float
    testers: bool = False       # the mean of a line over many testers rather than one hybrid


class Ability(NamedTuple):
    line: str
    value: float        # against the average line, on the trait's scale
    error: float        # its standard error
    reliability: float  # 0 is a guess, 1 is certain
    hybrids: int        # different hybrids of the line
    comparisons: int


def largest_group(rows: Sequence[Seen]) -> List[Seen]:
    """The rows that shared hybrids or shared parents connect; nothing compares lines outside it."""
    up: Dict[Hashable, Hashable] = {}

    def top(x: Hashable) -> Hashable:
        up.setdefault(x, x)
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x

    for r in rows:
        for node in [("e", r.entry)] + [("p", p) for p in r.parents]:
            up[top(node)] = top(("c", r.comparison))
    found = defaultdict(list)
    for r in rows:
        found[top(("c", r.comparison))].append(r)
    return max(found.values(), key=lambda g: (len({p for r in g for p in r.parents}), len(g)), default=[])


class _Fit(NamedTuple):
    likelihood: float
    lines: np.ndarray
    errors: np.ndarray
    entries: np.ndarray
    between: float


class Trials:
    """The comparisons of one company and trait, ready to be fitted."""

    def __init__(self, rows: Sequence[Seen]):
        beside = defaultdict(set)
        for r in rows:
            beside[r.comparison].add(r.entry)
        self.rows = largest_group([r for r in rows if len(beside[r.comparison]) > 1])
        self.entries = sorted({r.entry for r in self.rows})
        self.lines = sorted({p for r in self.rows for p in r.parents})
        at, line_at = {e: i for i, e in enumerate(self.entries)}, {p: i for i, p in enumerate(self.lines)}
        n = len(self.entries)
        self.left, self.right, self.square, self.free = np.zeros((n, n)), np.zeros(n), 0.0, 0
        self.of = np.zeros((n, len(self.lines)))
        self.testers = np.zeros(n, bool)
        within = defaultdict(list)
        for r in self.rows:
            within[r.comparison].append((at[r.entry], r.value))
            self.testers[at[r.entry]] = r.testers
            for p in r.parents:
                self.of[at[r.entry], line_at[p]] = 1
        for seen in within.values():
            idx, y = np.array([i for i, _ in seen]), np.array([v for _, v in seen], float)
            y -= y.mean()
            np.add.at(self.left, (idx, idx), 1.0)
            np.add.at(self.left, (idx[:, None], idx[None, :]), -1.0 / len(idx))
            np.add.at(self.right, idx, y)
            self.square += float(y @ y)
            self.free += len(idx) - 1

    def fit(self, lines: float, crosses: float) -> _Fit:
        n = len(self.entries)
        own = crosses + (2 - self.of.sum(1)) * lines  # an unnamed parent varies as much as a named one
        own[self.testers] = 0.01
        spread = lines * self.of @ self.of.T + np.diag(own)
        whole = np.eye(n) + self.left @ spread
        solved = np.linalg.solve(whole, np.column_stack([self.right, self.left]))
        a, q = solved[:, 0], solved[:, 1:]
        noise = max((self.square - float(self.right @ spread @ a)) / max(self.free, 1), 1e-9)
        left_over = lines - lines ** 2 * np.einsum("ij,ij->j", self.of, q @ self.of)
        return _Fit(-0.5 * (self.free * np.log(noise) + np.linalg.slogdet(whole)[1]), lines * self.of.T @ a,
                    np.sqrt(np.maximum(left_over, 0) * noise), spread @ a, lines * noise)


def abilities(rows: Sequence[Seen]) -> List[Ability]:
    trials = Trials(rows)
    if len(trials.lines) < SMALLEST:
        return []
    fit = max((trials.fit(a, b) for a, b in RATIOS), key=lambda f: f.likelihood)
    hybrids, comparisons = defaultdict(set), defaultdict(set)
    for r in trials.rows:
        for p in r.parents:
            comparisons[p].add(r.comparison)
            if not r.testers:
                hybrids[p].add(r.entry)
    return [Ability(p, float(fit.lines[i]), float(fit.errors[i]), float(1 - fit.errors[i] ** 2 / fit.between),
                    len(hybrids[p]), len(comparisons[p])) for i, p in enumerate(trials.lines)]


def beside_like_lines(values: Sequence[float], maturity: Sequence[float], year: Sequence[Optional[float]],
                      pool: Sequence[Optional[str]]) -> np.ndarray:
    """Each value less what lines of its maturity, year and pool usually have.

    Later lines are better and full-season lines yield more, so a bare value mostly tells when and
    where a line was used. The few lines at either end of the maturity range are compared with the
    nearest maturity that has enough lines, so a curve through two or three points never judges them.
    """
    maturity = np.clip(np.array(maturity, float), *np.percentile(np.array(maturity, float), [3, 97]))

    def filled(x: Sequence[Optional[float]], scale: float) -> np.ndarray:
        x = np.array([np.nan if v is None else v for v in x], float)
        middle = np.nanmean(x) if np.isfinite(x).any() else 0.0
        return np.where(np.isfinite(x), (x - middle) / scale, 0.0)

    y, rm, when = np.array(values, float), filled(maturity, 10), filled(year, 5)
    columns = [np.ones(len(y)), rm, rm ** 2, rm ** 3, when, np.array([(p == "SS") - (p == "NSS") for p in pool], float)]
    x = np.column_stack(columns)
    weight, *_ = np.linalg.lstsq(x, y, rcond=None)
    return y - x @ weight
