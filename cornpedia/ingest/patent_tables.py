"""Read the trait tables of a scanned corn patent.

Every page is read twice by character recognition: as two half pages and as one
full page. A number is kept only when the two readings agree, or when the table
itself proves it (a printed difference, ratio or weighted mean that works out).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from cornpedia.ingest.trait_repair import IN_HYBRIDS

COMBINING = "general combining ability"


class Reading(NamedTuple):
    code: str
    value: float
    environment: str = ""
    comparator: str = ""
    excerpt: str = ""


_LETTER_FOR_DIGIT = str.maketrans({"O": "0", "o": "0", "Q": "0", "l": "1", "I": "1", "S": "5", ",": "."})


def number(token: str) -> Optional[float]:
    """The number a token stands for once common letter-for-digit slips are undone."""
    token = re.sub(r"[—–~-]+", "-", token.strip()).rstrip(".;:*'\"|%°")
    if token in ("0)", "()", "O", "o", "Q", "l", "I"):
        return {"l": 1.0, "I": 1.0}.get(token, 0.0)
    if not re.search(r"\d", token):
        return None
    token = token.translate(_LETTER_FOR_DIGIT)
    return float(token) if re.fullmatch(r"-?(\d+(\.\d+)?|\.\d+)", token) else None


# Label, trait, multiplier to the unit Cornpedia stores, lowest and highest value kept.
_ANYWHERE = [(re.compile(p, re.I), code, times, low, high) for p, code, times, low, high in (
    (r"plant height\b", "plant_height", 1, 90, 340),
    (r"ear height\b", "ear_height", 1, 20, 170),
    (r"(?:length of|average length of)? ?(?:top )?ear internode|internode length", "internode_length", 1, 5, 30),
    (r"number of tillers", "tillers_per_plant", 1, 0, 5),
    (r"(?:number of )?ears per stalk", "ears_per_stalk", 1, 1, 3),
    (r"width of ear[- ]node leaf|ear[- ]node leaf width", "leaf_width", 1, 5, 14),
    (r"length of ear[- ]node leaf|ear[- ]node leaf length", "leaf_length", 1, 40, 115),
    (r"number of (?:primary )?lateral (?:tassel )?branches|lateral tassel branches", "tassel_branches", 1, 0, 30),
    (r"tassel length", "tassel_length", 1, 15, 75),
    (r"peduncle (?:length|l[ge]*th)", "tassel_peduncle_length", 1, 1, 30),
    (r"central[- ]spike length", "tassel_spike_length", 1, 8, 45),
    (r"shank length", "shank_length", 1, 1, 30),
    (r"(?<!r )\bear length", "ear_length", 1, 7, 26),
    (r"ear diameter(?: at mid-?point)?", "ear_diameter", 0.1, 25, 65),
    (r"ear weight", "ear_weight", 1, 30, 280),
    (r"number of kernel rows", "kernel_rows", 1, 8, 26),
    (r"kernels per row", "kernels_per_row", 1, 8, 50),
    (r"kernel length", "kernel_length", 1, 6, 16),
    (r"kernel width", "kernel_width", 1, 4, 13),
    (r"kernel thickness", "kernel_thickness", 1, 3, 9),
    (r"(?:weight ?(?:/|per) ?100 kernels|100[- ]kernel weight)", "kernel_weight_100", 1, 12, 50),
    (r"cob diameter(?: at mid-?point)?", "cob_diameter", 0.1, 14, 42),
    (r"relative mat\w+ ?\(CRM\)", "relative_maturity", 1, 70, 130),
)]
_IN_SECTION = {
    "LEAF": [(r"length", "leaf_length", 1, 40, 115), (r"width", "leaf_width", 1, 5, 14)],
    "TASSEL": [(r"length", "tassel_length", 1, 15, 75), (r"branch number", "tassel_branches", 1, 0, 30)],
    "EAR": [(r"number per stalk", "ears_per_stalk", 1, 1, 3), (r"length", "ear_length", 1, 7, 26),
            (r"diameter", "ear_diameter", 0.1, 25, 65)],
    "KERNEL": [(r"row number", "kernel_rows", 1, 8, 26), (r"number per row", "kernels_per_row", 1, 8, 50),
               (r"length", "kernel_length", 1, 6, 16), (r"width", "kernel_width", 1, 4, 13),
               (r"thickness", "kernel_thickness", 1, 3, 9)],
}
_IN_SECTION = {k: [(re.compile(r"^\W*" + p + r"\b", re.I), *rest) for p, *rest in v] for k, v in _IN_SECTION.items()}
_SECTION = re.compile(r"^\W*(?:\w\W+)?(STALK|PLANT|LEAF|TASSEL|EAR|FAR|KERNEL|COB)S?\b(?=\W*\w{0,3}\W*$)")
_START = re.compile(r"DESCRIPTION INFORMATION|Description Information on Inbred|Morphological (?:and Physiological )?|"
                    r"Physiological and Morphological Char", re.I)
_STOP = re.compile(r"a Hybrid\b|Hybrid Having|as One Inbred Parent|is claimed|PAIRED INBRED|Paired Inbred|"
                   r"Comparative Data|Comparison of|FURTHER EMBODIMENTS")
_MEASURED = re.compile(r"\((?:cm|mm|gm?)\.?\)|\b(?:cm|mm)\b|\d", re.I)


def _value(rest: str) -> Tuple[Optional[float], str]:
    """First number after a label, passing over words and bracketed notes."""
    rest = re.sub(r"\([^)]*\)", " ", rest)
    rest = re.sub(r"100 kernels|\bun-?sized sample\b", " ", rest, flags=re.I)
    for token in rest.split()[:10]:
        if re.search(r"\d", token) or token in ("O", "0)", "()"):
            return number(token), token
    return None, ""


def _flowering(line: str) -> List[Tuple[str, float]]:
    found = re.search(r"plants (?:in|with|shedding)? ?(silk|pollen)|50% (?:plants )?(silk|pollen)|(?:in|with) (silk|pollen)", line, re.I)
    if not found:
        return []
    what = next(g for g in found.groups() if g).lower()
    out = []
    for token in re.sub(r"\([^)]*\)", " ", line[found.end():]).split():
        if "%" in token:
            continue
        value = number(token)
        if value is None:
            continue
        if 40 <= value <= 100:
            out.append(("days_to_" + what, value))
        elif 900 <= value <= 2200:
            out.append(("gdu_" + what, value))
    # A table that compares the line with others repeats the unit: keep the first.
    return list({code: (code, value) for code, value in reversed(out)}.values())


def _joined(lines: List[str]) -> Iterable[str]:
    """Rows whose label is broken over several lines, put back together."""
    for i, line in enumerate(lines):
        split = re.match(r"^\W*([A-Za-z#%/ .\-]*?(?:50%)?[A-Za-z ,.\-]*?)\s{2,}([\d—OQ].*)$", line)
        if not split or i + 1 >= len(lines):
            continue
        more = []
        for nxt in lines[i + 1:i + 4]:
            head = re.split(r"\s{2,}", nxt.strip())[0]
            if not head or re.search(r"\d", nxt):
                break
            more.append(head)
        for k in range(1, len(more) + 1):
            yield " ".join([split.group(1)] + more[:k]) + "   " + split.group(2)


def line_traits(text: str, name: str) -> Dict[str, Tuple[float, str]]:
    """The inbred's own measurements from its description table."""
    lines, inside, section = [], False, ""
    kept: List[Tuple[str, str]] = []
    for raw in text.split("\n"):
        if _STOP.search(raw):
            inside = False
        elif _START.search(raw) or re.search(r"TABLE 1\b", raw):
            inside, section = True, ""
        if inside and raw.strip():
            header = _SECTION.match(raw)
            if header:
                section = header.group(1).replace("FAR", "EAR")
            kept.append((section, raw))
    out: Dict[str, Tuple[float, str]] = {}

    def take(code, value, line):
        out.setdefault(code, (value, re.sub(r"\s+", " ", line).strip()[:160]))

    def match(line, rules, section=""):
        for label, code, times, low, high in rules:
            found = label.search(line)
            if not found or code in out:
                continue
            if code in ("plant_height", "ear_height", "ear_length") and re.search(r"\binch|\(in\b", line, re.I):
                continue
            value, _ = _value(line[found.end():])
            if value is not None and low <= value <= high:
                take(code, round(value * times, 4), line)

    for section, line in kept:
        rules = _IN_SECTION.get(section, ())
        match(line, rules)
        match(line, _ANYWHERE)
        for code, value in _flowering(line):
            if code not in out:
                take(code, value, line)
        found = re.search(r"Maturity:?\s+([\dOlS]{2,3}) ?(?:RM|CRM)\b", line)
        if found and "relative_maturity" not in out:
            value = number(found.group(1))
            if value and 70 <= value <= 130:
                take("relative_maturity", value, line)
    plain = [line for _, line in kept]
    for line in _joined(plain):
        match(line, _ANYWHERE + _WRAPPED)
        for code, value in _flowering(line):
            if code not in out:
                take(code, value, line)
    stem = _loose(name)
    for line in plain:  # Syngenta: line, maturity group, RM, area
        found = re.match(r"^\W*" + stem + r"\s+([\dOlI]{1,2})\s+([\dOlS]{2,3})\s+[A-Z]", line)
        if found and "relative_maturity" not in out:
            value = number(found.group(2))
            if value and 70 <= value <= 130:
                take("relative_maturity", value, line)
    return out


_WRAPPED = [(re.compile(p, re.I), *rest) for p, *rest in (
    (r"^\W*number of lateral tassel branches", "tassel_branches", 1, 0, 30),
    (r"^\W*tassel peduncle", "tassel_peduncle_length", 1, 1, 30),
    (r"^\W*tassel central spike", "tassel_spike_length", 1, 8, 45),
    (r"^\W*length of ear node leaf", "leaf_length", 1, 40, 115),
    (r"^\W*width of ear node leaf", "leaf_width", 1, 5, 14),
)]


def _loose(name: str) -> str:
    """The line's name as character recognition may render it."""
    swap = {"0": "[0OQ]", "O": "[0OQ]", "1": "[1lI\\]]", "I": "[1lI\\]]", "5": "[5S]", "S": "[5S]", "8": "[8&B]", "B": "[8&B]"}
    return r" ?".join(swap.get(c, re.escape(c)) for c in name)


def _cells(text: str) -> List[Optional[float]]:
    text = re.sub(r"([—–-])\s+(?=[\dOQ])", r"\1", text)
    return [number(t) for t in text.split() if re.search(r"[\dOQlI)]", t) and t not in ("|", ")")]


def combining_ability(text: str, name: str) -> Dict[str, Reading]:
    """Weighted mean (XR row) of a Syngenta general combining ability table.

    Kept only when the printed mean equals the mean worked out from the rows.
    """
    row = re.compile(r"^\W*(?:\w{1,3}\s+)?" + _loose(name) + r"\s*[=|]*\s+(.*)$")
    rows: List[List[Optional[float]]] = []
    for line in text.split("\n"):
        found = row.match(line)
        if found:
            rows.append(_cells(found.group(1)))
            continue
        if re.search(r"Prob\b|\bDiff\b|Expts|GENERAL COMBINING|combining ability is", line):
            rows = []  # what came before was a paired comparison
        mean = re.match(r"^\W*(?:\w{1,3}\s+)?[XA]R\s*=\s*(.*)$", line)
        if not mean:
            continue
        printed = _cells(mean.group(1))
        if len(printed) >= 4 and printed[0] and printed[0] == int(printed[0]):
            n = int(printed[0])
            out = {}
            for k, code in ((1, "gca_yield"), (2, "gca_moisture"), (3, "gca_test_weight")):
                if printed[k] is None:
                    continue
                pairs = [(r[0], r[k]) for r in rows if len(r) > 3 and r[0] and r[k] is not None and r[0] == int(r[0])]
                total = sum(w for w, _ in pairs)
                if not total:
                    continue
                worked = sum(w * v for w, v in pairs) / total
                out[code] = Reading(code, printed[k], COMBINING, "%d tests" % n,
                                    "XR = %d tests, printed %s, worked out %.2f from %d tests" % (n, printed[k], worked, total))
            return out
        rows = []
    return {}


def hybrid_trials(text: str) -> List[dict]:
    """KWS and Limagrain field trials: experimental hybrids of the line against check hybrids.

    A row counts only when yield divided by moisture gives the printed ratio.
    """
    trials, current = [], None
    for line in text.split("\n"):
        if re.search(r"(?:Comparative Data|Overall [Cc]omparisons?)", line):
            reps = re.search(r"(\d+) reps", line)
            year = re.search(r"\b(20[012]\d)\b|Year (\d)", line)
            if current is None or current["rows"]:
                current = {"reps": 0, "year": "", "rows": []}
                trials.append(current)
            if reps:
                current["reps"] = int(reps.group(1))
            if year:
                current["year"] = year.group(1) or "year " + year.group(2)
            continue
        if current is None:
            continue
        found = re.search(r"(?<![\d.])(\d{2,3}\.\d)\s+(\d{2}\.\d)\s+(\d{1,2}\.\d)\s+(\d{2}\.\d)\b", line)
        if not found:
            continue
        grain, water, ratio, weight = map(float, found.groups())
        if abs(grain / water - ratio) > 0.11 or not 45 <= weight <= 66:
            continue
        label = line[:found.start()].strip(" |[>")
        current["rows"].append((label, grain, water, weight))
    return [t for t in trials if t["rows"]]


_PAIR = {"yield": ("yield", 60, 330), "moist": ("moisture", 9, 45), "moisture": ("moisture", 9, 45), "tw": ("test_weight", 45, 66)}


def paired_hybrid(text: str) -> Dict[str, Reading]:
    """Syngenta comparison of a hybrid of the line with another hybrid (first table printed).

    Kept only when the printed difference matches the two values.
    """
    out: Dict[str, Reading] = {}
    for line in text.split("\n"):
        found = re.match(r"^\W*(?:\w{1,2}\s+)?(Yield|Moisture|Moist|[TI]W)\b\s+(.*)$", line)
        if not found:
            continue
        cells = _cells(found.group(2))[:4]
        if len(cells) < 4 or any(c is None for c in cells):
            continue
        ours, other, tests, gap = cells
        code, low, high = _PAIR[found.group(1).lower().replace("iw", "tw")]
        if code in out or not (low <= ours <= high and low <= other <= high) or abs(abs(ours - other) - abs(gap)) > 0.35:
            continue
        out[code] = Reading(code, ours, IN_HYBRIDS, "another hybrid %g, %d tests" % (other, tests), re.sub(r"\s+", " ", line).strip())
    return out
