"""Parse maize pedigree strings (Purdy, PVP and patent notation)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from cornpedia.names import clean_text, name_key

# Purdy dose notation. *n = n doses of the recurrent parent.
#   *2 = BC1 = 75% recurrent / 25% donor
#   *3 = BC2 = 87.5 / 12.5
# A<n<B  is the same as B*n/A  (B recurrent). We prefer *n in display.
# A>n>B  is the same as A*n/B  (A recurrent, arrows point at the donor).
_BC_LEFT = re.compile(r"^(?P<donor>.+?)\s*<\s*(?P<n>\d+)\s*<\s*(?P<rec>.+)$")
_BC_RIGHT = re.compile(r"^(?P<rec>.+?)\s*>\s*(?P<n>\d+)\s*>\s*(?P<donor>.+)$")
_STAR_BC = re.compile(r"^(?P<rec>.+?)\s*\*\s*(?P<n>\d+)\s*/\s*(?P<donor>.+)$")
# A selection out of a bracketed cross has the same expected parents as the cross.
_SELECTION = re.compile(r"^(?P<cross>\(.+\))\s*(?:(?:uncoded\s+)?selection|X-\d+)$", re.IGNORECASE)
_LT_SPAN = re.compile(r"(.+?)\s*<\s*(\d+)\s*<\s*(.+)")
_GT_SPAN = re.compile(r"(.+?)\s*>\s*(\d+)\s*>\s*(.+)")


@dataclass
class ParentRef:
    name: str
    role: str  # female, male, recurrent, donor, constituent, unknown
    contribution: Optional[float] = None
    raw_token: str = ""


@dataclass
class ParsedPedigree:
    raw: str
    female: Optional[str] = None
    male: Optional[str] = None
    parents: List[ParentRef] = field(default_factory=list)
    ok: bool = False
    kind: str = "unknown"  # biparental, backcross, threeway, doublecross, multicross, composite, population


def _split_top_slashes(expr: str) -> List[str]:
    """Split on top-level '/' that is not inside parentheses."""
    depth = 0
    last = 0
    parts: List[str] = []
    for i, ch in enumerate(expr):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "/" and depth == 0:
            bit = expr[last:i].strip()
            if bit:
                parts.append(bit)
            last = i + 1
    tail = expr[last:].strip()
    if tail:
        parts.append(tail)
    return parts


def _split_top_slash(expr: str) -> Optional[Tuple[str, str]]:
    parts = _split_top_slashes(expr)
    if len(parts) >= 2:
        return parts[0], "/".join(parts[1:]).strip() if len(parts) > 2 else parts[1]
    return None


def bc_recurrent_fraction(doses: int) -> float:
    """Expected nuclear fraction of the recurrent parent after *n doses.

    *2 = BC1 = 0.75; *3 = BC2 = 0.875; *4 = BC3 = 0.9375.
    """
    n = max(1, int(doses))
    return 1.0 - 0.5 ** n


def pretty_pedigree(raw: object) -> Optional[str]:
    """Rewrite A<n<B and A>n>B to the *n dose form (easier to read)."""
    text = clean_text(raw)
    if not text:
        return None

    def _lt(match):
        donor, n, rec = match.group(1).strip(), match.group(2), match.group(3).strip()
        return "{}*{} / {}".format(rec, n, donor)

    def _gt(match):
        rec, n, donor = match.group(1).strip(), match.group(2), match.group(3).strip()
        return "{}*{} / {}".format(rec, n, donor)

    prev = None
    out = text
    for _ in range(6):
        if out == prev:
            break
        prev = out
        out = _LT_SPAN.sub(_lt, out)
        out = _GT_SPAN.sub(_gt, out)
    return out


def _strip_outer_parens(expr: str) -> str:
    expr = expr.strip()
    while expr.startswith("(") and expr.endswith(")"):
        depth = 0
        balanced = True
        for i, ch in enumerate(expr):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(expr) - 1:
                    balanced = False
                    break
        if balanced and depth == 0:
            expr = expr[1:-1].strip()
        else:
            break
    return expr


def _is_population(expr: str) -> bool:
    u = expr.upper()
    if re.search(r"\bC\d+\b", u) and "/" not in expr and "<" not in expr and ">" not in expr:
        return True
    if re.search(r"BSSS|LANCASTER SURECROP|SYNTHETIC|POPULATION|COMPOSITE", u):
        if "/" not in expr and "<" not in expr and ">" not in expr:
            return True
    return False


def _balanced(expr: str) -> bool:
    depth = 0
    for ch in expr:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth < 0:
            return False
    return depth == 0


def _backcross(pattern: re.Pattern, expr: str) -> Optional[re.Match]:
    """A backcross covers the whole expression only if neither side cuts a bracket in two."""
    match = pattern.match(expr)
    if match and _balanced(match.group("rec")) and _balanced(match.group("donor")):
        return match
    return None


def _bc_result(raw: str, rec: str, donor: str, doses: int, female_is_donor: bool) -> ParsedPedigree:
    rec = _strip_outer_parens(rec)
    donor = _strip_outer_parens(donor)
    rec_frac = bc_recurrent_fraction(doses)
    don_frac = 1.0 - rec_frac
    result = ParsedPedigree(raw=raw, ok=True, kind="backcross")
    result.female = donor if female_is_donor else rec
    result.male = rec if female_is_donor else donor
    result.parents = [
        ParentRef(rec, "recurrent", rec_frac, rec),
        ParentRef(donor, "donor", don_frac, donor),
        ParentRef(result.female, "female", don_frac if female_is_donor else rec_frac, result.female),
        ParentRef(result.male, "male", rec_frac if female_is_donor else don_frac, result.male),
    ]
    return result


def _leaf(raw: str, name: str) -> ParsedPedigree:
    name = _strip_outer_parens(name)
    result = ParsedPedigree(raw=raw, ok=False, kind="unknown")
    result.parents = [ParentRef(name, "unknown", 1.0, name)]
    return result


def _is_expanded(parsed: ParsedPedigree) -> bool:
    return parsed.kind in {"biparental", "backcross", "threeway", "doublecross", "multicross", "composite"}


def _scale_parents(parsed: ParsedPedigree, weight: float, fallback_role: str) -> List[ParentRef]:
    """Scale a side of a cross. Drops duplicate female/male copies of BC parents."""
    seen = set()
    out: List[ParentRef] = []
    preferred = [p for p in parsed.parents if p.role in {"recurrent", "donor", "constituent", "female", "male"}]
    if not preferred:
        preferred = list(parsed.parents)
    for pref in preferred:
        key = name_key(pref.name) or pref.name
        if key in seen:
            continue
        if pref.role in {"female", "male"} and any(
            (name_key(q.name) or q.name) == key and q.role in {"recurrent", "donor"}
            for q in preferred
        ):
            continue
        seen.add(key)
        role = pref.role if pref.role not in {"unknown", ""} else fallback_role
        frac = (pref.contribution if pref.contribution is not None else 1.0) * weight
        out.append(ParentRef(pref.name, role, frac, pref.raw_token or pref.name))
    if not out and parsed.parents:
        p0 = parsed.parents[0]
        out.append(ParentRef(p0.name, fallback_role, weight, p0.raw_token or p0.name))
    return out


def _combine_cross(raw: str, left: ParsedPedigree, right: ParsedPedigree) -> ParsedPedigree:
    lrefs = _scale_parents(left, 0.5, "female")
    rrefs = _scale_parents(right, 0.5, "male")
    # Outer 50% parent keeps female/male; expanded grandparents are constituents.
    if _is_expanded(left):
        for pref in lrefs:
            if pref.role in {"female", "male", "recurrent", "donor"}:
                pref.role = "constituent"
    if _is_expanded(right):
        for pref in rrefs:
            if pref.role in {"female", "male", "recurrent", "donor"}:
                pref.role = "constituent"
    parents = lrefs + rrefs
    nuniq = len({name_key(p.name) or p.name for p in parents})
    if nuniq <= 2 and not _is_expanded(left) and not _is_expanded(right):
        kind = "biparental"
    elif nuniq == 3:
        kind = "threeway"
    elif nuniq == 4:
        kind = "doublecross"
    else:
        kind = "multicross"
    result = ParsedPedigree(raw=raw, ok=True, kind=kind, parents=parents)
    fem = next((p for p in lrefs if not _is_expanded(left)), None)
    male = next((p for p in rrefs if not _is_expanded(right)), None)
    result.female = fem.name if fem else (lrefs[0].name if lrefs else None)
    result.male = male.name if male else (rrefs[0].name if rrefs else None)
    return result


def _parse_expr(expr: str, raw: str) -> ParsedPedigree:
    expr = _strip_outer_parens(expr)
    if not expr:
        return ParsedPedigree(raw=raw, ok=False)
    selection = _SELECTION.match(expr)
    if selection and _balanced(selection.group("cross")):
        return _parse_expr(selection.group("cross"), raw)

    bc = _backcross(_BC_LEFT, expr)
    if bc:
        return _bc_result(raw, bc.group("rec"), bc.group("donor"), int(bc.group("n")), female_is_donor=True)
    bc = _backcross(_BC_RIGHT, expr)
    if bc:
        return _bc_result(raw, bc.group("rec"), bc.group("donor"), int(bc.group("n")), female_is_donor=False)
    star = _backcross(_STAR_BC, expr)
    if star:
        return _bc_result(raw, star.group("rec"), star.group("donor"), int(star.group("n")), female_is_donor=False)

    if "&" in expr and "/" not in expr:
        parts = [p.strip() for p in expr.split("&") if p.strip()]
        if len(parts) >= 2:
            frac = 1.0 / len(parts)
            result = ParsedPedigree(raw=raw, ok=True, kind="composite")
            result.parents = [ParentRef(p, "constituent", frac, p) for p in parts]
            return result

    parts = _split_top_slashes(expr)
    if len(parts) >= 2:
        # Parenthesized A / (B / C) is two parts; unparenthesized A / B / C is
        # left-associative ((A / B) / C) = 25 / 25 / 50.
        acc = _parse_expr(parts[0], parts[0])
        for piece in parts[1:]:
            nxt = _parse_expr(piece, piece)
            acc = _combine_cross(raw, acc, nxt)
        return acc

    if _is_population(expr):
        result = ParsedPedigree(raw=raw, ok=False, kind="population")
        result.parents = [ParentRef(expr, "unknown", None, expr)]
        return result

    return _leaf(raw, expr)


def parse_pedigree(raw: object) -> ParsedPedigree:
    text = clean_text(raw)
    if not text:
        return ParsedPedigree(raw="", ok=False)
    expr = text.replace("×", "/").replace(" x ", " / ").replace(" X ", " / ")
    expr += ")" * max(0, expr.count("(") - expr.count(")"))
    return _parse_expr(expr, text)


def opposite_admixture(pool, ss_frac: float, nss_frac: float):
    """Fraction of expected nuclear genome from the opposing heterotic pool."""
    if pool == "SS":
        return float(nss_frac or 0.0)
    if pool == "NSS":
        return float(ss_frac or 0.0)
    if ss_frac or nss_frac:
        return float(min(ss_frac or 0.0, nss_frac or 0.0))
    return None


def founder_contributions(edges_by_child, founder_keys, start_id, max_depth=12):
    """Walk pedigree edges; return {founder_id: expected nuclear fraction}."""
    cache = {}

    def walk(node_id, depth):
        if node_id in cache:
            return dict(cache[node_id])
        if depth > max_depth:
            return {}
        if node_id in founder_keys:
            return {node_id: 1.0}
        parents = edges_by_child.get(node_id) or []
        if not parents:
            key_match = founder_keys.get(node_id)
            return {node_id: 1.0} if key_match else {}
        acc = {}
        weight_sum = 0.0
        weighted = []
        for parent_id, contrib in parents:
            if parent_id is None:
                continue
            c = contrib if contrib is not None else 0.5
            weighted.append((parent_id, c))
            weight_sum += c
        if weight_sum <= 0:
            return {}
        for parent_id, c in weighted:
            frac = c / weight_sum
            sub = walk(parent_id, depth + 1)
            if not sub and parent_id in founder_keys:
                sub = {parent_id: 1.0}
            for fid, fval in sub.items():
                acc[fid] = acc.get(fid, 0.0) + frac * fval
        cache[node_id] = acc
        return acc

    return walk(start_id, 0)
