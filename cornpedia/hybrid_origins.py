"""Trace inbreds back to the commercial hybrids named in published pedigrees.

A line has *hybrid origin* when its pedigree, or the pedigree of any ancestor,
names a Pioneer commercial hybrid (``P3737``, ``P3180 Selection``,
``Pioneer 3369``). Only Pioneer hybrids are recognised, because the published
strings write other companies' hybrids in ways that look like inbred codes.

Only the published text (``inbreds.pedigree_raw``) is read, never the curated
edges in ``ingest/captures.py``. Shares are expectations from the pedigree, not
measured genome. A parent we cannot resolve counts as zero, so every share is a
lower bound.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from cornpedia.names import name_key
from cornpedia.pedigree import bc_recurrent_fraction, _split_top_slashes, _strip_outer_parens

# Firms stay separate, as they were before the mergers; only spellings fold.
_FIRM_SPELLING = {
    "Pioneer / Corteva": "Pioneer",
    "GARST": "Garst",
    "GOLDEN HARVEST": "Golden Harvest",
    "Holden's Foundation Seeds": "Holden",
    "HOEGEMEYER": "Hoegemeyer",
}
HYBRID_OWNER = "Pioneer"

_HYBRID = re.compile(r"^P(?:IONEER)?\s*(3\d{3}|\d{3}[A-Z]?|[1-9]\d{3})\b", re.I)
_SUFFIX = re.compile(
    r"\s+(derivative|(plant )?selection|recovery|conversion|trait conver\w+|sister|sel)$", re.I
)
_CONVERSION = re.compile(r"(HT|WX)$")
_STAR = re.compile(r"^([^/<>()]+?)\*(\d+)\s*/\s*([^/<>()]+)$")
_ARROW = re.compile(r"([<>])\s*(\d+|\?)\s*\1")
# "A>?>B" states a backcross without its dose; treat it as four.
_UNKNOWN_DOSES = 4


def firm_name(origin: Optional[str]) -> Optional[str]:
    return _FIRM_SPELLING.get(origin, origin) if origin else None


def hybrid_code(token: object) -> Optional[str]:
    """``P3180 Selection`` / ``Pioneer 3180`` -> ``P3180``; None for an inbred."""
    match = _HYBRID.match(str(token or "").strip())
    return "P" + match.group(1).upper() if match else None


def pedigree_sources(raw: Optional[str], weight: float = 1.0) -> List[Tuple[str, float]]:
    """Every named source in one pedigree string, with its expected share.

    Unlike ``parse_pedigree`` this expands crosses nested inside a backcross and
    reads ``>?>``, so no source is left hidden inside a compound token.
    """
    expr = _strip_outer_parens(raw or "")
    if not expr:
        return []
    star = _STAR.match(expr)
    if star:
        expr = "{}>{}>{}".format(*star.groups())
    parts = _split_top_slashes(expr)
    if len(parts) > 1:
        out = pedigree_sources(parts[0])
        for part in parts[1:]:
            out = [(n, w * 0.5) for n, w in out] + pedigree_sources(part, 0.5)
        return [(n, w * weight) for n, w in out]
    for match in _ARROW.finditer(expr):
        left, right = expr[:match.start()], expr[match.end():]
        if left.count("(") != left.count(")"):
            continue
        doses = _UNKNOWN_DOSES if match.group(2) == "?" else int(match.group(2))
        frac = bc_recurrent_fraction(doses)
        recurrent, donor = (left, right) if match.group(1) == ">" else (right, left)
        return (pedigree_sources(recurrent, weight * frac)
                + pedigree_sources(donor, weight * (1 - frac)))
    if "&" in expr:
        # Nested groups hold "/" or arrows and were split above.
        bits = [b for b in expr.split("&") if b.strip()]
        if len(bits) > 1:
            return [s for b in bits for s in pedigree_sources(b, weight / len(bits))]
    return [(expr, weight)]


@dataclass
class Origin:
    """One commercial hybrid reaching a line through one entry line."""

    hybrid: str
    entry_id: int        # line whose own pedigree names the hybrid
    share: float
    path: Tuple[int, ...]  # focus line first, entry line last


class HybridOrigins:
    """In-memory index over the published pedigrees. Build once per database."""

    def __init__(self, lines: List[dict]):
        self.lines: Dict[int, dict] = {}
        self._by_key = defaultdict(list)
        for rec in lines:
            rec = dict(rec)
            rec["firm"] = firm_name(rec.get("germplasm_origin"))
            self.lines[int(rec["id"])] = rec
            # Bare stubs carry no pedigree and would only make names ambiguous.
            if rec["firm"] or rec.get("pedigree_raw"):
                self._by_key[name_key(rec["display_name"])].append(int(rec["id"]))
        self._memo: Dict[int, Dict[Tuple[str, int], Origin]] = {}

    @classmethod
    def from_conn(cls, conn: sqlite3.Connection) -> "HybridOrigins":
        rows = conn.execute(
            """
            SELECT i.id, i.display_name, i.slug, i.germplasm_origin, i.pedigree_raw,
                   i.pool, i.heterotic_primary, i.protection_status,
                   (SELECT MIN(SUBSTR(COALESCE(p.application_date, p.issue_date), 1, 4))
                      FROM protection p WHERE p.inbred_id = i.id) AS first_filed
            FROM inbreds i
            """
        ).fetchall()
        return cls([dict(r) for r in rows])

    def _resolve(self, token: str, firm: Optional[str]) -> Optional[int]:
        """Same company first, else a name that only one line carries."""
        key = name_key(_SUFFIX.sub("", token.strip(" .[]"))) or ""
        found = self._by_key.get(key) or self._by_key.get(_CONVERSION.sub("", key)) or []
        if not found and firm == HYBRID_OWNER:
            found = self._by_key.get("PH" + key) or []
        same = [i for i in found if self.lines[i]["firm"] == firm]
        if len(same) == 1:
            return same[0]
        return found[0] if len(found) == 1 else None

    def _walk(self, line_id: int) -> Dict[Tuple[str, int], Origin]:
        if line_id in self._memo:
            return self._memo[line_id]
        self._memo[line_id] = {}  # also stops a pedigree that loops onto itself
        rec = self.lines.get(line_id)
        if not rec or not rec.get("pedigree_raw"):
            return {}
        out: Dict[Tuple[str, int], Origin] = {}
        strongest: Dict[Tuple[str, int], float] = {}

        def add(code, entry, share, path):
            key = (code, entry)
            if key not in out:
                out[key] = Origin(code, entry, 0.0, path)
                strongest[key] = 0.0
            out[key].share += share
            if share > strongest[key]:
                strongest[key], out[key].path = share, path

        for token, weight in pedigree_sources(rec["pedigree_raw"]):
            code = hybrid_code(token)
            if code:
                add(code, line_id, weight, (line_id,))
                continue
            parent = self._resolve(token, rec["firm"])
            if parent is None or parent == line_id:
                continue
            for origin in self._walk(parent).values():
                add(origin.hybrid, origin.entry_id, weight * origin.share,
                    (line_id,) + origin.path)
        self._memo[line_id] = out
        return out

    def origins(self, line_id: int) -> List[Origin]:
        return sorted(self._walk(int(line_id)).values(), key=lambda o: (-o.share, o.hybrid))

    def share(self, line_id: int) -> float:
        return sum(o.share for o in self._walk(int(line_id)).values())

    def _is_receiving_line(self, rec: dict) -> bool:
        return bool(rec["firm"]) and rec["firm"] != HYBRID_OWNER

    def hybrids(self) -> List[Tuple[str, int]]:
        """(hybrid, number of other companies' lines that trace to it), most first."""
        count: Dict[str, int] = defaultdict(int)
        for line_id, rec in self.lines.items():
            if self._is_receiving_line(rec):
                for code in {o.hybrid for o in self._walk(line_id).values()}:
                    count[code] += 1
        return sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))

    def lines_from(self, hybrid: str) -> List[dict]:
        """Other companies' lines that trace to one hybrid, largest share first."""
        rows = []
        for line_id, rec in self.lines.items():
            if not self._is_receiving_line(rec):
                continue
            hits = [o for o in self.origins(line_id) if o.hybrid == hybrid]
            if hits:
                rows.append({
                    **rec,
                    "share": sum(o.share for o in hits),
                    "direct": any(o.entry_id == line_id for o in hits),
                    "entries": [self.lines[o.entry_id]["display_name"] for o in hits],
                })
        rows.sort(key=lambda r: (not r["direct"], -r["share"], r["display_name"]))
        return rows
