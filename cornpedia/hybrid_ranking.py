"""Rank hybrids that never met, through the check hybrids their patents share.

Each printed comparison has its own level (its fields, its year), so only the
differences inside it count. A hybrid's estimate comes from all comparisons it
is in, pulled towards the average when there are few. Hybrids that no chain of
shared checks connects are never put in one ranking.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, Hashable, List, NamedTuple, Sequence, Tuple

import numpy as np

SHRINK = 0.1  # error variance over hybrid variance; the best of 0.03 to 3 for most traits when patents were left out
SMALLEST = 10  # hybrids in a connected group before it is ranked


class Seen(NamedTuple):
    comparison: Hashable  # the table, or part of it, whose rows share their fields
    hybrid: str
    value: float


class Rank(NamedTuple):
    hybrid: str
    group: int           # 1 is the largest connected group
    estimate: float      # on the trait's own scale
    error: float         # standard error of the estimate against the group's average hybrid
    comparisons: int
    rank: int            # 1 has the highest value
    of: int


def groups(rows: Sequence[Seen]) -> List[List[Seen]]:
    """Rows split into sets that shared hybrids connect, largest first."""
    up: Dict[Hashable, Hashable] = {}

    def top(x: Hashable) -> Hashable:
        up.setdefault(x, x)
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x

    for r in rows:
        up[top(("c", r.comparison))] = top(("h", r.hybrid))
    found = defaultdict(list)
    for r in rows:
        found[top(("h", r.hybrid))].append(r)
    return sorted(found.values(), key=lambda g: (-len({r.hybrid for r in g}), min(r.hybrid for r in g)))


def estimates(rows: Sequence[Seen], shrink: float = SHRINK) -> Tuple[List[str], np.ndarray, np.ndarray]:
    """Hybrid, its difference from the average, and that difference's standard error."""
    hybrids = sorted({r.hybrid for r in rows})
    at = {h: i for i, h in enumerate(hybrids)}
    within = defaultdict(list)
    for r in rows:
        within[r.comparison].append((at[r.hybrid], r.value))
    n = len(hybrids)
    left, right, square, used = np.zeros((n, n)), np.zeros(n), 0.0, 0
    for seen in within.values():
        idx = np.array([i for i, _ in seen])
        y = np.array([v for _, v in seen], float)
        y -= y.mean()
        np.add.at(left, (idx, idx), 1.0)
        np.add.at(left, (idx[:, None], idx[None, :]), -1.0 / len(idx))
        np.add.at(right, idx, y)
        square += float(y @ y)
        used += len(idx) - 1
    inverse = np.linalg.inv(left + shrink * np.eye(n))
    u = inverse @ right
    noise = max(square - float(u @ right), 0.0) / max(used, 1)
    # The tables hold no information on the common level, which the average carries.
    centre = np.eye(n) - 1.0 / n
    return hybrids, u - u.mean(), np.sqrt(np.maximum(np.diag(centre @ inverse @ centre), 0) * noise)


def rank(rows: Sequence[Seen], smallest: int = SMALLEST) -> List[Rank]:
    alone = defaultdict(set)
    for r in rows:
        alone[r.comparison].add(r.hybrid)
    rows = [r for r in rows if len(alone[r.comparison]) > 1]
    out: List[Rank] = []
    for number, part in enumerate(groups(rows), 1):
        hybrids, u, error = estimates(part)
        if len(hybrids) < smallest:
            break
        level = float(np.mean([r.value for r in part]))
        tables = defaultdict(set)
        for r in part:
            tables[r.hybrid].add(r.comparison)
        for place, i in enumerate(np.argsort(-u, kind="stable"), 1):
            out.append(Rank(hybrids[i], number, level + float(u[i]), float(error[i]), len(tables[hybrids[i]]), place, len(hybrids)))
    return out
