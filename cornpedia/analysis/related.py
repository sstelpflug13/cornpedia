"""How two lines are related, from their pedigrees.

Coancestry is the chance that the two lines carry the same copy of a gene from a
known ancestor. Lines count as fully inbred, and a parent nobody published counts
as unrelated, so the figure is a lower bound.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Tuple

_USED_ROLES = ("female", "male", "recurrent", "donor", "constituent", "derived", "capture")
_DEFAULT_SHARE = 0.5


@dataclass
class SharedAncestor:
    line_id: int
    share_a: float  # expected share of line A that comes from this ancestor
    share_b: float
    path_a: Tuple[int, ...]  # line A first, the ancestor last; the strongest route
    path_b: Tuple[int, ...]


@dataclass
class Relationship:
    coancestry: float
    label: str
    shared: List[SharedAncestor] = field(default_factory=list)


class Pedigrees:
    """Every parent link in memory. Build once per database."""

    def __init__(self, links):
        """``links`` holds (child, parent, role, contribution)."""
        best: Dict[int, Dict[int, Tuple[int, float]]] = defaultdict(dict)
        for child, parent, role, contribution in links:
            if role not in _USED_ROLES or child == parent:
                continue
            rank = _USED_ROLES.index(role)
            if parent not in best[child] or rank < best[child][parent][0]:
                share = _DEFAULT_SHARE if contribution is None else float(contribution)
                best[child][parent] = (rank, share)
        self.parents: Dict[int, List[Tuple[int, float]]] = {}
        for child, found in best.items():
            total = sum(share for _, share in found.values())
            # Repeated records can add up to more than one whole line.
            self.parents[child] = [(p, share / max(1.0, total)) for p, (_, share) in found.items()]
        self._depth: Dict[int, int] = {}
        self.coancestry = lru_cache(maxsize=200_000)(self._coancestry)

    @classmethod
    def from_conn(cls, conn: sqlite3.Connection) -> "Pedigrees":
        return cls([tuple(r) for r in conn.execute(
            "SELECT child_id, parent_id, role, contribution FROM pedigree_edges "
            "WHERE parent_id IS NOT NULL ORDER BY id"
        )])

    def depth(self, line: int, _trail: frozenset = frozenset()) -> int:
        """Longest known chain of parents; an ancestor always has less than its descendant."""
        if line not in self._depth:
            trail = _trail | {line}
            above = [self.depth(p, trail) for p, _ in self.parents.get(line, []) if p not in trail]
            self._depth[line] = 1 + max(above, default=-1)
        return self._depth[line]

    def _coancestry(self, a: int, b: int) -> float:
        if a == b:
            return 1.0
        if (self.depth(a), a) < (self.depth(b), b):
            return self.coancestry(b, a)
        # ``a`` is not an ancestor of ``b``, so it can be replaced by its parents.
        return sum(
            share * self.coancestry(p, b) for p, share in self.parents.get(a, [])
            if self.depth(p) < self.depth(a)
        )

    def ancestry(self, line: int) -> Dict[int, Tuple[float, Tuple[int, ...]]]:
        """Each ancestor's expected share of the line, and the strongest route to it."""
        shares: Dict[int, float] = defaultdict(float)
        route = {line: (1.0, (line,))}
        shares[line] = 1.0
        waiting = {line}
        while waiting:
            node = max(waiting, key=lambda i: (self.depth(i), i))  # youngest first
            waiting.remove(node)
            for parent, share in self.parents.get(node, []):
                if self.depth(parent) >= self.depth(node):
                    continue
                shares[parent] += shares[node] * share
                strength = route[node][0] * share
                if parent not in route or strength > route[parent][0]:
                    route[parent] = (strength, route[node][1] + (parent,))
                waiting.add(parent)
        return {i: (shares[i], route[i][1]) for i in shares}

    def relationship(self, a: int, b: int) -> Relationship:
        up_a, up_b = self.ancestry(a), self.ancestry(b)
        common = set(up_a) & set(up_b)
        # Keep the nearest: drop a shared ancestor reached only through another one.
        covered = set()
        for i in common:
            covered |= set(self.ancestry(i)) - {i}
        shared = [
            SharedAncestor(i, up_a[i][0], up_b[i][0], up_a[i][1], up_b[i][1])
            for i in common - covered
        ]
        shared.sort(key=lambda s: -s.share_a * s.share_b)
        return Relationship(self.coancestry(a, b), self._label(a, b, up_a, up_b, common), shared)

    def _label(self, a, b, up_a, up_b, common) -> str:
        if a == b:
            return "The same line"
        for up, low in ((up_a, b), (up_b, a)):
            if low in up:
                steps = len(up[low][1]) - 1
                return {1: "Parent and progeny", 2: "Grandparent and grandprogeny"}.get(
                    steps, "Ancestor and descendant, {} generations apart".format(steps)
                )
        parents_a = {p for p, _ in self.parents.get(a, [])}
        parents_b = {p for p, _ in self.parents.get(b, [])}
        if parents_a & parents_b:
            return "Full siblings" if parents_a == parents_b and len(parents_a) > 1 else "Half siblings"
        if common:
            return "Related through older lines"
        if not parents_a or not parents_b:
            return "Not known: a pedigree is missing"
        return "No shared ancestor on file"
