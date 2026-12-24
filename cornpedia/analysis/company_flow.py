"""Where each company's lines came from, decade by decade.

A line's published pedigree is walked back until it leaves the company that bred
it, and the expected share is credited to the company it came from. Only the
published text is read. A share whose source has no known owner stays "Not recorded".
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, List

from cornpedia.hybrid_origins import HybridOrigins, hybrid_code, pedigree_sources

OWN = "Its own older lines"
UNKNOWN = "Not recorded"
PUBLIC = "Public"
OTHER = "Other companies"
MAIN = (
    "Pioneer", "DeKalb", "Monsanto", "Syngenta", "Holden", "Mycogen", "Limagrain",
    "Garst", "Golden Harvest", "Asgrow",
)
_SAME = {"Monsanto / Bayer": "Monsanto", "Mycogen / Agrigenetics": "Mycogen"}
_PUBLIC = re.compile(
    r"univ|\bstate\b|ndsu|usda|\baes\b|ag ?alumni|canada-|france-|rural development|public|purdue"
    r"|^(ohio|iowa|minnesota|mississippi|tennessee|virginia)$", re.I
)
# Public lines that later pedigrees cite by name but the catalog holds without an owner.
_PUBLIC_LINE = re.compile(r"^(A|B|C|CI|CM|H|Mo|MS|N|NC|ND|Oh|Os|Pa|R|T|Va|W|WF)\d{1,3}[A-Z]?$")
# Code prefixes that belong to one company, for parents the catalog holds without an owner.
_PREFIX = (
    (re.compile(r"^PH[A-Z0-9]{2,5}$"), "Pioneer"),
    (re.compile(r"^LHE?\d{2,3}[A-Z]{0,2}$"), "Holden"),
    (re.compile(r"^NP\d{3,4}$"), "Syngenta"),
    (re.compile(r"^DK\d{3}$"), "DeKalb"),
)


def owner_of_name(name: str) -> str:
    if _PUBLIC_LINE.match(name):
        return PUBLIC
    return next((firm for pattern, firm in _PREFIX if pattern.match(name)), UNKNOWN)


def company(firm) -> str:
    if not firm:
        return UNKNOWN
    firm = _SAME.get(firm, firm)
    if firm in MAIN:
        return firm
    return PUBLIC if _PUBLIC.search(firm) else OTHER


class CompanyFlow:
    def __init__(self, origins: HybridOrigins):
        self.index = origins
        self._memo: Dict[int, Dict[str, float]] = {}

    def owner(self, line_id: int) -> str:
        rec = self.index.lines[line_id]
        return company(rec["firm"]) if rec["firm"] else owner_of_name(rec["display_name"])

    def sources(self, line_id: int) -> Dict[str, float]:
        """Expected share of a line by the company it came from. Adds up to 1."""
        if line_id in self._memo:
            return self._memo[line_id]
        rec, mine = self.index.lines[line_id], self.owner(line_id)
        self._memo[line_id] = {OWN: 1.0}  # also ends any loop in the text
        out: Dict[str, float] = defaultdict(float)
        for token, share in pedigree_sources(rec["pedigree_raw"]):
            if hybrid_code(token):
                out[OWN if mine == "Pioneer" else "Pioneer"] += share
                continue
            parent = self.index._resolve(token, rec["firm"])
            if parent is None or parent == line_id:
                name = owner_of_name(token.strip())
                out[OWN if name == mine else name] += share
            elif self.owner(parent) != mine:
                out[self.owner(parent)] += share
            elif self.index.lines[parent]["pedigree_raw"]:
                for name, part in self.sources(parent).items():
                    out[name] += share * part
            else:
                out[OWN] += share
        self._memo[line_id] = dict(out) or {UNKNOWN: 1.0}
        return self._memo[line_id]

    def table(self) -> List[dict]:
        """One row per company, decade of first filing and source: summed line equivalents."""
        total: Dict[tuple, float] = defaultdict(float)
        lines: Dict[tuple, int] = defaultdict(int)
        for line_id, rec in self.index.lines.items():
            year = str(rec.get("first_filed") or "")
            if not year.isdigit() or not rec["pedigree_raw"] or not rec["firm"]:
                continue
            key = (self.owner(line_id), int(year) // 10 * 10)
            lines[key] += 1
            for source, share in self.sources(line_id).items():
                total[key + (source,)] += share
        return [
            {"company": c, "decade": d, "source": s, "lines": round(v, 3), "n_lines": lines[c, d]}
            for (c, d, s), v in sorted(total.items())
        ]
