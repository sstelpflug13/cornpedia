"""The home page: Stiff Stalk and Non-Stiff Stalk lines as two joined spirals.

Distance from the middle of a spiral is the filing year. Each family keeps its
own arc, so an arm is a family. ``galaxy_data`` collects everything the page
needs, including each line's profile; ``galaxy_html`` puts it in the page.
"""

from __future__ import annotations

import bisect
import json
import math
import random
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from cornpedia.analysis.measured import DISEASE, GROUPS as TRAIT_GROUPS, HYBRID, Measured
from cornpedia.analysis.stories import stories
from cornpedia.maturity import COLUMNS, approximate, best, short
from cornpedia.names import company_fold
from cornpedia.product_names import sold_as
from cornpedia.viz.brand import logo_img
from cornpedia.viz.colours import COMPANY_COLOUR, paint, parent_company
from cornpedia.viz.scale import RATING_STEPS, colour_steps, quantile

TEMPLATE = Path(__file__).with_name("galaxy.html")
GROUPS = {"BSSS": 0, "Iodent": 1, "Lancaster": 2, "LANC": 2}  # 3 is other Non-Stiff Stalk, 4 not placed
STATUSES = (
    "on-patent", "on-pvp", "pending-pvp", "off-patent", "ex-pvp", "never-protected", "no-record",
)
NAMED_PARENT_ONLY = len(STATUSES)
CORE_TRAITS = ("plant_height", "ear_height", "ear_length", "kernel_rows", "kernel_weight_100")
_COMMERCIAL_HYBRID = re.compile(r"P\d{4}")
FEWEST_LINES = 15  # a trait needs this many lines to be worth a colour
RING_YEARS = (1985, 2000, 2015)
FIRST_YEAR = 1960  # older lines sit in the middle


def trait_layers(lines: Dict[int, dict], measured: Measured) -> List[dict]:
    """Everything the map can be coloured or filtered by, with each line's value."""
    found = [("Whole line", "rm", "Relative maturity, printed or estimated", "days",
              {i: round(best(r)[0]) for i, r in lines.items() if best(r)[0]})]
    for place, tables in (("line", TRAIT_GROUPS), ("hybrid", (("Averages of its test hybrids", HYBRID),))):
        for title, table in tables:
            for code, trait in table.items():
                values = measured.values.get((place, code), {})
                rating = table is DISEASE or trait.unit == "of 9"
                found.append((title, ("t_" if place == "line" else "h_") + code, trait.name,
                              "of 9" if rating else trait.unit, values))
    out = []
    for title, key, name, unit, values in found:
        values = {i: round(v, 1) for i, v in values.items() if i in lines}
        if len(values) < FEWEST_LINES:
            continue
        steps = RATING_STEPS if unit == "of 9" else colour_steps(list(values.values()))
        out.append({"group": title, "key": key, "name": name, "unit": unit, "steps": steps,
                    "whole": all(v == int(v) for v in values.values()), "values": values})
    return out


class _Spiral:
    """Positions of one pool's lines, centred on (0, 0) with radius about 1."""

    def __init__(self, ids, parents, kids, years, group, weight, turn, start, rng):
        self.ids, self.parents, self.kids, self.years = ids, parents, kids, years
        self.group, self.weight, self.turn, self.start, self.rng = group, weight, turn, start, rng

    def _family_tree(self):
        """Hang each line on its same-pool parent with the most patented descendants."""
        own, up, down, roots = set(self.ids), {}, defaultdict(list), []
        for i in self.ids:
            best = None
            for p in sorted((p for p in self.parents[i] if p in own), key=lambda p: -self.weight(p)):
                j, seen = p, set()
                while j is not None and j != i and j not in seen:
                    seen.add(j)
                    j = up.get(j)
                if j != i:  # hanging i here makes no loop
                    best = p
                    break
            up[i] = best
            (down[best] if best else roots).append(i)
        return down, roots

    def place(self) -> Dict[int, Tuple[float, float]]:
        down, roots = self._family_tree()
        families = {r: self._walk(r, down) for r in roots}
        size = {i: 1 for i in self.ids}
        for family in families.values():
            for i in reversed(family):
                size[i] += sum(size[k] for k in down[i])
        main_group = {r: Counter(map(self.group, f)).most_common(1)[0][0] for r, f in families.items()}
        big = sorted((r for r in roots if size[r] > 7), key=lambda r: (main_group[r], -size[r]))
        angle: Dict[int, float] = {}
        sectors = defaultdict(list)
        if big:
            gap = 0.05
            unit = (2 * math.pi - gap * len(big)) / sum(size[r] ** 0.8 for r in big)
            low = 0.0
            for r in big:
                high = low + unit * size[r] ** 0.8
                self._spread(r, low, high, down, size, angle)
                sectors[main_group[r]].append((low, high))
                low = high + gap
        everywhere = [s for group in sectors.values() for s in group] or [(0.0, 2 * math.pi)]
        for r in roots:
            if r in angle:
                continue
            options = sectors.get(self.group(r)) or everywhere
            low, high = self.rng.choices(options, [b - a for a, b in options])[0]
            middle = self.rng.uniform(low, high)
            for i in families[r]:
                angle[i] = middle + self.rng.gauss(0, 0.012)
        known = sorted(self.years[i] or 1990 for i in self.ids)
        out = {}
        for i in self.ids:
            r = self._radius(i, known)
            theta = angle[i] + self.turn * r + self.start
            out[i] = (r * 0.93 * math.cos(theta), r * math.sin(theta))
        return out

    def rings(self) -> List[Tuple[int, float]]:
        """The radius each marked year falls at."""
        known = sorted(self.years[i] or 1990 for i in self.ids)
        return [(year, round(self._reach(year, known), 3)) for year in RING_YEARS]

    @staticmethod
    def _walk(root, down) -> List[int]:
        order, queue = [], [root]
        while queue:
            i = queue.pop()
            order.append(i)
            queue += down[i]
        return order

    @staticmethod
    def _spread(root, low, high, down, size, angle) -> None:
        queue = [(root, low, high)]
        while queue:
            i, low, high = queue.pop()
            angle[i] = (low + high) / 2
            kids = sorted(down[i], key=size.get)
            kids = kids[::2] + kids[1::2][::-1]  # the largest branch in the middle
            total = sum(size[k] for k in kids)
            for k in kids:
                width = (high - low) * size[k] / total
                queue.append((k, low, low + width))
                low += width

    def _radius(self, i, known) -> float:
        year = self.years[i]
        if not year:
            dated = [self.years[p] for p in self.parents[i] if self.years.get(p)]
            year = dated[0] + 5 if dated else self.rng.choice(known)
        return max(0.05, self._reach(year, known) + self.rng.gauss(0, 0.022))

    @staticmethod
    def _reach(year, known) -> float:
        rank = (bisect.bisect_left(known, year) + bisect.bisect_right(known, year)) / 2 / len(known)
        spread = 0.65 * rank ** 0.5 + 0.35 * (year - FIRST_YEAR) / (known[-1] - FIRST_YEAR or 1)
        return 0.1 + 0.9 * spread


def _estimated_years(filed: Dict[int, int], kids) -> Dict[int, int]:
    """Filing year, or five years before the first dated child; 0 where neither exists."""
    out: Dict[int, int] = {}

    def year(i, seen=()):
        if i in filed:
            return filed[i]
        if i not in out:
            dated = [y for y in (year(j, seen + (i,)) for j in kids[i] if j not in seen) if y]
            out[i] = min(dated) - 5 if dated else 0
        return out[i]

    for i in list(kids):
        year(i)
    out.update(filed)
    return out


def _hybrids(conn, lines, parents) -> List[tuple]:
    """(name, parent, parent, their names, year, patent) from every place a hybrid is listed."""
    found = [tuple(r) for r in conn.execute(
        """SELECT name, female_id, male_id, female_name, male_name,
                  COALESCE(issue_date, application_date), patent_no
           FROM hybrids WHERE crop_type='field_corn' ORDER BY id"""
    )]
    have = {(h[0], i) for h in found for i in h[1:3] if i}
    listed: Dict[tuple, tuple] = {}
    for iid, name, other, other_name, year, patent in conn.execute(
        """SELECT l.inbred_id, l.hybrid_name, l.other_parent_id, l.other_parent_name,
                  COALESCE(h.issue_date, h.application_date), h.patent_no
           FROM hybrid_links l LEFT JOIN sources s ON s.id=l.source_id LEFT JOIN hybrids h ON h.id=l.hybrid_id
           WHERE IFNULL(s.code, '')<>'g2f' AND IFNULL(h.name, l.hybrid_name)=l.hybrid_name ORDER BY l.id"""
    ):
        if (name, iid) not in have:
            listed.setdefault(
                (name, frozenset((iid, other))), (name, iid, other, "", other_name, year, patent)
            )
    found += listed.values()
    for i, r in lines.items():  # hybrids that pedigrees name as a parent, such as P3737
        if r["is_stub"] and _COMMERCIAL_HYBRID.fullmatch(r["display_name"]) and len(parents[i]) == 2:
            found.append((r["display_name"], *parents[i], "", "", None, None))
    return found


def _maturity(line: dict) -> str:
    """The profile's text, such as "≈111 days, estimated from 36 hybrids"."""
    value, basis = best(line)
    if value is None:
        return ""
    return "{} days{}".format(short(line), ", {}{}".format(basis[0].lower(), basis[1:]) if approximate(line) else "")


def galaxy_data(conn: sqlite3.Connection) -> dict:
    keys = (
        "id", "display_name", "slug", "pool", "heterotic_primary", "germplasm_origin",
        "pedigree_raw", "protection_status", "is_stub", "n_patented_progeny",
        "n_patented_descendants", "n_commercial_hybrids", "n_patented_hybrids", "g2f_context", *COLUMNS,
    )
    lines = {r[0]: dict(zip(keys, r)) for r in conn.execute(
        "SELECT {} FROM inbreds WHERE crop_type='field_corn' ORDER BY id".format(", ".join(keys))
    )}
    parents, kids = defaultdict(list), defaultdict(list)
    for child, parent in conn.execute(
        "SELECT child_id, parent_id FROM pedigree_edges "
        "WHERE parent_id IS NOT NULL AND parent_id<>child_id ORDER BY id"
    ):
        if child in lines and parent in lines and parent not in parents[child]:
            parents[child].append(parent)
            kids[parent].append(child)
    filed, records = {}, defaultdict(list)
    for iid, kind, number, applied, issued, certified, expires, term, abandoned in conn.execute(
        """SELECT inbred_id, kind, number, application_date, issue_date, certification_date,
                  expiration_date, term_expiration_date, abandoned
           FROM protection WHERE inbred_id IS NOT NULL ORDER BY id"""
    ):
        years = [int(d[:4]) for d in (applied, issued, certified) if d and d[:4].isdigit()]
        if years:
            filed[iid] = min(years + [filed.get(iid, 9999)])
        records[iid].append([kind, number or "", (term or expires or "")[:4], int(bool(abandoned))])
    hybrids = _hybrids(conn, lines, parents)
    crossed = {i for h in hybrids for i in h[1:3] if i}
    nodes = [
        i for i, r in lines.items()
        if (parents[i] or kids[i] or i in crossed or not r["is_stub"])
        and (not r["g2f_context"] or parents[i] or kids[i])
    ]

    def side(i):
        return {"SS": 0, "NSS": 1}.get(lines[i]["pool"], 2)

    def group(i):
        return (0, GROUPS.get(lines[i]["heterotic_primary"], 3) or 3, 4)[side(i)]

    def weight(i):
        return lines[i]["n_patented_descendants"] or 0

    years = _estimated_years(filed, kids)
    years = {i: max(FIRST_YEAR, years[i]) if years.get(i) else 0 for i in nodes}
    rng, at, rings = random.Random(4), {}, []
    for s, turn, start, centre in ((0, -2.1, 0.0, -0.98), (1, 2.1, math.pi * 1.05, 0.98)):
        ids = [i for i in nodes if side(i) == s]
        if ids:
            spiral = _Spiral(ids, parents, kids, years, group, weight, turn, start, rng)
            rings += [[s, *ring] for ring in spiral.rings()]
            for i, (x, y) in spiral.place().items():
                at[i] = (round(centre + x, 4), round(y, 4))

    order = sorted(nodes, key=weight)
    index = {i: k for k, i in enumerate(order)}
    shares = defaultdict(list)
    for iid, founder, share in conn.execute(
        """SELECT inbred_id, founder_id, contribution FROM founder_contributions
           WHERE method IN ('pedigree_path', 'kinship_imputed') ORDER BY contribution DESC, founder_id"""
    ):
        if iid in index and founder in lines and share >= 0.0025:
            shares[iid].append((founder, round(share, 4)))
    founders = {f: k for k, f in enumerate(sorted({f for v in shares.values() for f, _ in v}))}
    measured = Measured.from_conn(conn)
    traits, scale = defaultdict(dict), []
    for code in CORE_TRAITS:
        name, unit = next(table[code][:2] for _, table in TRAIT_GROUPS if code in table)
        found = measured.values.get(("line", code), {})
        scale.append([name, unit, *(quantile(list(found.values()) or [0], q) for q in (0.02, 0.5, 0.98))])
        for i, value in found.items():
            traits[i][code] = value
    layers = trait_layers({i: lines[i] for i in index}, measured)
    for layer in layers:
        layer["values"] = {index[i]: v for i, v in layer["values"].items()}
    companies: Dict[str, int] = {}
    houses = list(COMPANY_COLOUR)
    rows = []
    for i in order:
        r = lines[i]
        company = companies.setdefault(company_fold(r["germplasm_origin"]) or "", len(companies))
        status = NAMED_PARENT_ONLY if r["is_stub"] else STATUSES.index(r["protection_status"])
        rows.append([
            r["display_name"], side(i), group(i), company, filed.get(i, 0), status,
            r["n_patented_progeny"] or 0, weight(i), r["n_commercial_hybrids"] or 0,
            r["n_patented_hybrids"] or 0, _maturity(r),
            (r["pedigree_raw"] or "")[:160], *at.get(i, (None, None)), r["slug"],
        ])
    across, sides, counted = Counter(), Counter(), set()
    for h in hybrids:
        a, b = h[1:3]
        if a in index and b in index:
            pair = tuple(sorted((side(a), side(b))))
            if pair == (0, 1):
                across[index[a], index[b]] += 1
            if h[6] and h[0] not in counted:  # a three-way hybrid is listed once per parent line
                counted.add(h[0])
                sides[pair] += 1
    sold = sold_as()
    other_names: dict = {}
    for i, alias in conn.execute(
        "SELECT a.inbred_id, a.alias FROM aliases a JOIN inbreds i ON i.id=a.inbred_id "
        "WHERE a.alias_key != i.canonical_name AND a.alias_key NOT IN (SELECT canonical_name FROM inbreds) ORDER BY a.alias"
    ):
        if i in index:
            other_names.setdefault(index[i], []).append(alias)
    return {
        "n": rows,
        "e": [[index[p], index[c]] for c in order for p in parents[c] if p in index],
        "h": [
            [h[0], index.get(h[1], h[3] or ""), index.get(h[2], h[4] or ""), int((h[5] or "0")[:4]), h[6] or ""]
            for h in hybrids if h[1] in index or h[2] in index
        ],
        # each line's other names, for the search box
        "a": other_names,
        # every hybrid for the search box: name, product names, address, parents
        "q": [[name, sold.get(name, ""), slug, (pedigree or "")[:60]] for name, slug, pedigree in conn.execute(
            "SELECT name, slug, pedigree_raw FROM hybrids WHERE crop_type='field_corn' ORDER BY name")],
        "rings": rings,
        "x": [[a, b, n] for (a, b), n in across.items()],
        "f": [[lines[f]["display_name"],
               {"SS": 0, "NSS": GROUPS.get(lines[f]["heterotic_primary"], 3) or 3}.get(lines[f]["pool"], 4)] for f in founders],
        "s": {index[i]: [[founders[f], x] for f, x in v] for i, v in shares.items()},
        "c": list(companies),
        # each line's parent company, drawn like a trait layer but with names in place of steps
        "co": {"key": "company", "name": "Parent company", "unit": "", "names": houses,
               "colors": list(COMPANY_COLOUR.values()),
               "values": [houses.index(parent_company(lines[i]["germplasm_origin"])) for i in order]},
        "p": {index[i]: v for i, v in records.items() if i in index},
        "tr": scale,
        "layers": layers,
        "v": {index[i]: [v.get(code) for code in CORE_TRAITS] for i, v in traits.items() if i in index},
        "st": [[s["title"], [[text, [index[i] for i in ids if i in index]] for text, ids in s["steps"]]]
               for s in stories(conn, measured)],
        # patented hybrids that cross the two sides, and that stay on one
        "pp": [sides[0, 1], sides[0, 0] + sides[1, 1]],
    }


def galaxy_html(data: dict) -> str:
    """The page with its data inside, so that it needs no second request."""
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    page = paint(TEMPLATE.read_text(encoding="utf-8")).replace("<!--logo-->", logo_img(), 1)
    return page.replace("<script>", "<script>window.GALAXY=" + payload + "</script>\n<script>", 1)
