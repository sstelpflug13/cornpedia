"""How much of each line's pedigree comes from the opposing heterotic pool.

A line's published pedigree is walked back to its oldest recorded ancestors, and each of
those counts for the pool it is filed under. A commercial hybrid counts half for each pool when a
line bred straight out of it is filed under both. Whatever cannot be placed that way stays "not
recorded"; it is never counted as the line's own pool or as zero. Shares are expectations
from the pedigree, not measured genome.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pandas as pd

from cornpedia.analysis.related import Pedigrees
from cornpedia.analysis.trends import MIN_LINES, owner
from cornpedia.config import NSS_FOUNDERS, SS_FOUNDERS
from cornpedia.hybrid_origins import HybridOrigins, hybrid_code, pedigree_sources
from cornpedia.names import name_key

POOLS = ("SS", "NSS")
FOUNDER_POOL = {name_key(n): pool for pool, names in zip(POOLS, (SS_FOUNDERS, NSS_FOUNDERS)) for n in names}
_HYBRID = re.compile(r"^P\d{4}$")  # the hybrid itself, not a plant selected out of it
_COMPOUND = re.compile(r"[/<>&]")  # a cross filed as if it were one parent


def pool_on_file(line: dict) -> Optional[str]:
    """The pool a line is filed under, if a source gives it and it names one side only."""
    group = line["heterotic_group"] or line["heterotic_primary"]
    if line["pool"] not in POOLS or not group or not has_sourced_pool(line):
        return None
    return None if _two_sided(group) else line["pool"]


def _two_sided(group: Optional[str]) -> bool:
    """"BSSS-Iodent" names both pools, "Lancaster-Iodent" and "BSSS-Unrelated" only one."""
    parts = set((group or "").replace("non-BSSS", "other").split("-")) - {"Unrelated"}
    return "BSSS" in parts and len(parts) > 1


def has_sourced_pool(line: dict) -> bool:
    notes = line["notes"] or ""
    return not (notes.startswith("Source not verified") and "heterotic group" in notes)


@dataclass
class Makeup:
    """Expected shares of one line's pedigree. The three add up to 1."""

    own: float
    opposing: float
    unknown: float
    sources: Dict[int, float] = field(default_factory=dict)  # opposing-pool ancestor -> share


class PoolMix:
    """Built once per database and kept in memory."""

    def __init__(self, lines: Dict[int, dict], links: List[tuple], two_pool_hybrids=()):
        self.lines = lines
        self.two_pool_hybrids = set(two_pool_hybrids)
        self.pedigrees = Pedigrees(links)
        self._memo: Dict[int, Dict[Tuple[str, int], float]] = {}
        self._entry_memo: Dict[Tuple[int, str], Dict[int, float]] = {}

    @classmethod
    def from_conn(cls, conn: sqlite3.Connection) -> "PoolMix":
        cursor = conn.execute(
            """SELECT id, canonical_name, display_name, slug, pool, heterotic_group, heterotic_primary, notes,
                      germplasm_origin, pedigree_raw, is_stub, IFNULL(g2f_context, 0) AS g2f_context
               FROM inbreds""")
        names = [c[0] for c in cursor.description]
        lines = {row[0]: dict(zip(names, row)) for row in cursor}
        for iid, filed in conn.execute(
                """SELECT inbred_id, MIN(COALESCE(NULLIF(application_date,''), NULLIF(issue_date,''),
                                                 NULLIF(certification_date,'')))
                   FROM protection WHERE inbred_id IS NOT NULL GROUP BY inbred_id"""):
            lines[iid]["year"] = int(filed[:4]) if filed else None
        links = defaultdict(list)
        for link in conn.execute("SELECT child_id, parent_id, role, contribution FROM pedigree_edges "
                                 "WHERE parent_id IS NOT NULL ORDER BY id"):
            links[link[0]].append(tuple(link))
        hybrids = {name_key(r["display_name"]): i for i, r in lines.items() if _HYBRID.match(r["display_name"])}
        cls._complete(lines, links, HybridOrigins.from_conn(conn), hybrids)
        both = {hybrids.get(name_key(r["pedigree_raw"])) for r in lines.values()
                if r["pedigree_raw"] and _two_sided(r["heterotic_group"]) and has_sourced_pool(r)}
        return cls(lines, [link for of in links.values() for link in of], both - {None})

    @staticmethod
    def _complete(lines, links, index: HybridOrigins, hybrids: Dict[str, int]) -> None:
        """Take a pedigree from its text where the stored links lose part of it.

        They hold a parent used on both sides of a double cross only once, skip a conversion
        whose number of backcrosses is not given, and file some nested crosses as one parent.
        """
        stored = Pedigrees([link for of in links.values() for link in of]).parents
        for iid, line in lines.items():
            of = stored.get(iid, [])
            whole = sum(share for _, share in of) > 0.99
            if not line["pedigree_raw"] or (whole and not any(_COMPOUND.search(lines[p]["display_name"]) for p, _ in of)):
                continue
            read = defaultdict(float)
            for token, share in pedigree_sources(line["pedigree_raw"]):
                parent = None if hybrid_code(token) else index._resolve(token, index.lines[iid]["firm"])
                if parent is None:  # a hybrid, or a parent known by name only
                    parent = next((p for p, _ in of if name_key(lines[p]["display_name"]) == name_key(token)), None)
                    parent = parent or hybrids.get(name_key(token))
                if parent not in (None, iid):
                    read[parent] += share
            if sum(read.values()) > sum(share for p, share in of if not _COMPOUND.search(lines[p]["display_name"])) + 0.01:
                links[iid] = [(iid, parent, "constituent", share) for parent, share in read.items()]

    def _from_parents(self, iid: int) -> Dict[Tuple[str, int], float]:
        out: Dict[Tuple[str, int], float] = defaultdict(float)
        for parent, share in self.pedigrees.parents.get(iid, []):
            if self.pedigrees.depth(parent) < self.pedigrees.depth(iid):  # skips a pedigree that loops
                for key, part in self._ancestor(parent).items():
                    out[key] += share * part
        return out

    def _ancestor(self, iid: int) -> Dict[Tuple[str, int], float]:
        """(pool, ancestor it was read from) -> share, for a line met as somebody's ancestor."""
        if iid not in self._memo:
            out, line = self._from_parents(iid), self.lines[iid]
            founder = FOUNDER_POOL.get(line["canonical_name"])
            pool = founder or pool_on_file(line)
            known = sum(out.values())
            if iid in self.two_pool_hybrids and not known:
                out = {("SS", iid): 0.5, ("NSS", iid): 0.5}
                known = 1
            # The pedigree ends here, so the line stands for its pool. A founder also stands
            # for the part of its own pedigree that was never published.
            if pool and (founder or not known) and known < 1:
                out[pool, iid] += 1 - known
            self._memo[iid] = dict(out)
        return self._memo[iid]

    def makeup(self, iid: int) -> Optional[Makeup]:
        """None for a line with no pool, where neither side is the opposing one."""
        pool = self.lines[iid]["pool"]
        if pool not in POOLS:
            return None
        found = self._from_parents(iid)
        sources = {i: share for (side, i), share in found.items() if side != pool}
        opposing = sum(sources.values())
        own = sum(found.values()) - opposing
        return Makeup(own, opposing, max(0.0, 1 - own - opposing), sources)

    def new_cross(self, iid: int) -> Optional[bool]:
        """Was the line itself bred from both pools? None when too little is known to say."""
        pool, known = self.lines[iid]["pool"], 0.0
        for parent, share in self.pedigrees.parents.get(iid, []):
            line = self.lines[parent]
            if parent in self.two_pool_hybrids:
                return True
            if line["pool"] in POOLS and has_sourced_pool(line):
                if line["pool"] != pool:
                    return True
                known += share
        return False if known > 0.99 else None

    def table(self) -> pd.DataFrame:
        """One row per protected line with a pool and a filing date."""
        rows = []
        for iid, line in self.lines.items():
            if line["is_stub"] or line["g2f_context"] or not line.get("year") or line["pool"] not in POOLS:
                continue
            mix = self.makeup(iid)
            rows.append({
                "id": iid, "line": line["display_name"], "slug": line["slug"], "pool": line["pool"],
                "company": owner(line["germplasm_origin"]), "year": line["year"], "decade": line["year"] // 10 * 10,
                "pedigree_raw": line["pedigree_raw"], "own": mix.own, "opposing": mix.opposing, "unknown": mix.unknown,
                "new_cross": self.new_cross(iid), "sourced": has_sourced_pool(line),
            })
        return pd.DataFrame(rows)

    def _entries(self, iid: int, pool: str) -> Dict[int, float]:
        """Line whose own cross brought the opposing pool in -> how much of ``iid`` came in there."""
        if (iid, pool) not in self._entry_memo:
            out: Dict[int, float] = defaultdict(float)
            for parent, share in self.pedigrees.parents.get(iid, []):
                if self.pedigrees.depth(parent) >= self.pedigrees.depth(iid):
                    continue
                opposing = sum(part for (side, _), part in self._ancestor(parent).items() if side != pool)
                line = self.lines[parent]
                if not opposing:
                    continue
                if parent in self.two_pool_hybrids or line["pool"] in POOLS and line["pool"] != pool \
                        or not self.pedigrees.parents.get(parent):
                    out[iid] += share * opposing
                else:
                    for entry, part in self._entries(parent, pool).items():
                        out[entry] += share * part
            self._entry_memo[iid, pool] = dict(out)
        return self._entry_memo[iid, pool]

    def top_crosses(self, ids, limit: int = 3) -> List[dict]:
        """The crosses through which the opposing pool came in, largest first, as part of that share."""
        total: Dict[int, float] = defaultdict(float)
        for iid in ids:
            for entry, share in self._entries(iid, self.lines[iid]["pool"]).items():
                total[entry] += share
        whole = sum(total.values())
        return [{"line": self.lines[i]["display_name"], "pedigree": self.lines[i]["pedigree_raw"], "part": share / whole}
                for i, share in sorted(total.items(), key=lambda kv: -kv[1])[:limit]]


def crosses_by_decade(lines: pd.DataFrame) -> pd.DataFrame:
    """Share of lines bred directly from both pools, among those whose parents' pools are known."""
    known = lines[lines["new_cross"].notna()]
    out = known.assign(crossed=known["new_cross"].astype(bool)).groupby(["company", "pool", "decade"], as_index=False).agg(
        n=("line", "size"), crossed=("crossed", "sum"))
    out["rate"] = (out["crossed"] / out["n"]).where(out["n"] >= MIN_LINES)
    return out


def by_decade(lines: pd.DataFrame) -> pd.DataFrame:
    """Average make-up for each company, pool and decade.

    ``rate`` is the opposing pool's part of the ancestry on record. It is left empty when the
    recorded ancestry adds up to fewer than MIN_LINES whole lines.
    """
    out = lines.groupby(["company", "pool", "decade"], as_index=False).agg(
        n=("line", "size"), own=("own", "mean"), opposing=("opposing", "mean"), unknown=("unknown", "mean"))
    known = out["own"] + out["opposing"]
    out["rate"] = (out["opposing"] / known).where(known * out["n"] >= MIN_LINES)
    return out
