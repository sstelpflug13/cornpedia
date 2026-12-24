"""Read the trait tables of a scanned corn patent.

Every page is read twice by character recognition: as two half pages and as one
full page. A number is kept only when the two readings agree, or when the table
itself proves it (a printed difference, ratio or weighted mean that works out).
"""

from __future__ import annotations

import re
from collections import defaultdict
from statistics import mean
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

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
    (r"number of tillers|# tillers per stalk", "tillers_per_plant", 1, 0, 5),
    (r"(?:number of )?ears per stalk", "ears_per_stalk", 1, 1, 3),
    (r"leaf width of blade|width of ear[- ]node leaf|ear[- ]node leaf width", "leaf_width", 1, 5, 14),
    (r"length of ear[- ]node leaf|ear[- ]node leaf length", "leaf_length", 1, 40, 115),
    (r"number of (?:primary )?lateral (?:tassel )?branches|lateral tassel branches", "tassel_branches", 1, 0, 30),
    (r"tassel length", "tassel_length", 1, 15, 75),
    (r"peduncle (?:length|l[ge]*th)", "tassel_peduncle_length", 1, 1, 30),
    (r"central[- ]spike length", "tassel_spike_length", 1, 8, 45),
    (r"shank length(?! \(scale)", "shank_length", 1, 1, 30),
    (r"(?<!r )\bear length", "ear_length", 1, 7, 26),
    (r"ear diameter(?: at mid-?point)?", "ear_diameter", 0.1, 25, 65),
    (r"ear diameter(?: at mid-?point)?", "ear_diameter", 1, 2.5, 6.5),
    (r"ear weight", "ear_weight", 1, 30, 280),
    (r"number of kernel rows|number of rows of grain on ear|# rows of kernels", "kernel_rows", 1, 8, 26),
    (r"kernels per row", "kernels_per_row", 1, 8, 50),
    (r"kernel length", "kernel_length", 1, 6, 16),
    (r"kernel width", "kernel_width", 1, 4, 13),
    (r"kernel thickness", "kernel_thickness", 1, 3, 9),
    (r"(?:weight ?(?:/|per) ?100 kernels|100[- ]kernel weight)", "kernel_weight_100", 1, 12, 50),
    (r"cob diameter(?: at mid-?point)?", "cob_diameter", 0.1, 14, 42),
    (r"cob diameter(?: at mid-?point)?", "cob_diameter", 1, 1.4, 4.2),
    (r"relative mat\w+ ?\(CRM\)", "relative_maturity", 1, 65, 130),
    (r"comparative relative(?: mat\w+)?(?=\s{2,}\d)", "relative_maturity", 1, 65, 130),  # label broken over two lines
)]
_IN_SECTION = {
    "LEAF": [(r"length", "leaf_length", 1, 40, 115), (r"width", "leaf_width", 1, 5, 14)],
    "TASSEL": [(r"length", "tassel_length", 1, 15, 75), (r"branch number", "tassel_branches", 1, 0, 30)],
    "EAR": [(r"number per stalk", "ears_per_stalk", 1, 1, 3), (r"length(?! \(depth)", "ear_length", 1, 7, 26),
            (r"diameter", "ear_diameter", 0.1, 25, 65), (r"diameter", "ear_diameter", 1, 2.5, 6.5)],
    "KERNEL": [(r"row number", "kernel_rows", 1, 8, 26), (r"number per row", "kernels_per_row", 1, 8, 50),
               (r"length", "kernel_length", 1, 6, 16), (r"width", "kernel_width", 1, 4, 13),
               (r"thickness", "kernel_thickness", 1, 3, 9)],
}
_IN_SECTION = {k: [(re.compile(r"^\W*(?:(?:\d{1,2}|[A-Za-z]{1,2})\W+)?" + p + r"\b(?! of)", re.I), *rest) for p, *rest in v] for k, v in _IN_SECTION.items()}
_SECTION = re.compile(r"^\W*(?:\w\W+)?(STALK|PLANT|LEAF|TASSEL|EAR|FAR|KERNEL|COB)S?\b(?=\W*\w{0,3}\W*$)")
_START = re.compile(r"DESCRIPTION INFORMATION|Description Information on Inbred|Morphological (?:and Physiological )?|"
                    r"Physiological and Morphological Char", re.I)
_STOP = re.compile(r"TABLE [2-9]|Hybrid Morph|Hybrid From|Hybrid Compar|a Hybrid\b|Hybrid Having|as One Inbred Parent|is claimed|PAIRED INBRED|Paired Inbred|"
                   r"Comparative Data|Comparison of|FURTHER EMBODIMENTS")
_MEASURED = re.compile(r"\((?:cm|mm|gm?)\.?\)|\b(?:cm|mm)\b|\d", re.I)


def _value(rest: str) -> Tuple[Optional[float], str]:
    """First number after a label, passing over words and bracketed notes."""
    if re.match(r"\W*(?:\d ?= ?)?(?:absent or )?(?:very )?(?:few|medium|many|short|long)\b", rest):
        return None, ""
    rest = re.sub(r"\([^)]*\)", " ", rest)
    rest = re.sub(r"100 kernels|\bun-?sized sample\b", " ", rest, flags=re.I)
    for k, token in enumerate(rest.split()[:12]):
        if k > 7 or re.fullmatch(r"(?i)description|measure\w*|from:?|is|was|a|used|can|limited", token) and token.lower() != "from":
            return None, ""
        if re.search(r"\d", token) or token in ("O", "0)", "()"):
            return number(token), token
    return None, ""


def _in_unit(rest: str, code: str) -> Optional[float]:
    """The value: centimetres where the patent gives inches, the middle of a range ("14 to 16")."""
    value, token = _value(rest)
    span = value is not None and re.match(r"\s*(?:to|-)\s*(\d{1,2})\b(?![.\d])", rest.split(token, 1)[1])
    if span and value < float(span.group(1)) <= 2 * value + 4:
        return (value + float(span.group(1))) / 2
    if value is not None and code in _LENGTHS and re.match(r"\s*(?:in\b|inch)", rest.split(token, 1)[1]):
        return round(value * 2.54, 1)
    return value


_LENGTHS = {"plant_height", "ear_height", "internode_length", "leaf_length", "leaf_width", "tassel_length",
            "tassel_peduncle_length", "tassel_spike_length", "ear_length", "shank_length", "husk_extension",
            "husk_leaf_length"}
_FLOWER = re.compile(r"(?<!from )(?:plants (?:in|with|shedding)? ?(silk|pollen)|50% (?:plants )?(silk|pollen)(?!ing)|(?:in|with) (silk|pollen)|days to (silk)ing from|days to (shed)ding from)", re.I)


def _flowering(line: str) -> List[Tuple[str, float]]:
    found = _FLOWER.search(line)
    if not found:
        return []
    what = next(g for g in found.groups() if g).lower().replace("shed", "pollen")
    if re.search(r"after 50%", line):
        return []
    out = []
    for token in re.sub(r"\([^)]*\)", " ", line[found.end():]).split():
        if "%" in token:
            continue
        value = number(token)
        if value is None:
            if out and re.match(r"[A-Za-z]{4}", token):
                break  # the neighbouring column has begun
            continue
        if 40 <= value <= 100 and "GDU GDU" not in line:
            out.append(("days_to_" + what, value))
        elif 900 <= value <= 2200:
            out.append(("gdu_" + what, value))
    # A table that compares the line with others repeats the unit: keep the first.
    return list({code: (code, value) for code, value in reversed(out)}.values())


def _joined(lines: List[str]) -> Iterable[str]:
    """Rows whose label is broken over several lines, put back together."""
    for i, line in enumerate(lines):
        if not re.search(r"\s{2,}[\d—OQ]", line):
            continue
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


def _days_below(text: str) -> str:
    """Bring "Days: 106" up beside the maturity label above it."""
    return re.sub(r"(relative maturity \(CRM\)):?([^\n]*)\n(\W*)Days:\W*(\d{2,3})\b",
                  r"\1   \4 \2\n\3", text, flags=re.I)


def line_traits(text: str, name: str) -> Dict[str, Tuple[float, str]]:
    """The inbred's own measurements from its description table."""
    text = _days_below(text)
    inside, section = False, ""
    kept: List[Tuple[str, str]] = []
    for raw in text.split("\n"):
        if _STOP.search(raw):
            inside = False
        elif re.search(r"TABLE 1\b", raw) or _START.search(raw) and "ybrid" not in raw and not re.search(r"[a-z] [a-z]+ [a-z]+ [a-z]+ [a-z]", raw):
            inside = True
            if "ontinued" not in raw:
                section = ""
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
            value = _in_unit(line[found.end():], code)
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


def candidates(text: str) -> Dict[str, set]:
    """Every number printed right after each trait's label, wherever it stands on the page."""
    text = _days_below(text)
    seen: Dict[str, set] = defaultdict(set)
    lines = [line for line in text.split("\n") if re.search(r"\d|\bO\b", line) or len(line) < 160]
    for line in [*lines, *_joined(lines)]:
        for label, code, times, low, high in _LOOSE:
            for found in label.finditer(line):
                value = _in_unit(line[found.end():], code)
                if value is not None and low <= value <= high:
                    seen[code].add(round(value * times, 4))
        for found in _FLOWER.finditer(line):
            for code, value in _flowering(line[found.start():]):
                seen[code].add(value)
        for token in re.findall(r"(?:Maturity:?|\(CRM\)|\s[\dlI]{1,2})\s+([\dOlS]{2,3})\b", line):
            value = number(token)
            if value and 70 <= value <= 130:
                seen["relative_maturity"].add(value)
    return seen


_WRAPPED = [(re.compile(p, re.I), *rest) for p, *rest in (
    (r"^\W*number of lateral tassel branches", "tassel_branches", 1, 0, 30),
    (r"^\W*tassel peduncle", "tassel_peduncle_length", 1, 1, 30),
    (r"^\W*tassel central spike", "tassel_spike_length", 1, 8, 45),
    (r"^\W*length of ear node leaf", "leaf_length", 1, 40, 115),
    (r"^\W*width of ear node leaf", "leaf_width", 1, 5, 14),
)]

_LOOSE = _ANYWHERE + _WRAPPED + [
    (re.compile(r"(?i)\b" + label.pattern[len(r"^\W*"):]), *rest)
    for rules in _IN_SECTION.values() for label, *rest in rules
]


def _loose(name: str) -> str:
    """The line's name as character recognition may render it."""
    swap = {"0": "[0OQ]", "O": "[0OQ]", "1": "[1lI\\]]", "I": "[1lI\\]]", "5": "[5S]", "S": "[5S]", "8": "[8&B]", "B": "[8&B]"}
    return r" ?".join(swap.get(c, re.escape(c)) for c in name)


def _cells(text: str) -> List[Optional[float]]:
    text = re.sub(r"[—–-]+\s*(?=[\dOQ])", " -", re.sub(r"[—–~-]\s+[—–-]", "-", text))
    return [number(t) for t in text.split() if re.search(r"[\dOQlI)]", t) and t not in ("|", ")")]


def combining_ability(text: str, name: str) -> Dict[str, Tuple[float, int, bool]]:
    """Weighted mean (XR row) of a Syngenta general combining ability table.

    Gives value, number of tests, and whether the mean worked out from the rows
    of the table equals the printed one.
    """
    row = re.compile(r"(?:^|\s)" + _loose(name) + r"(?=[\s=|—-])[\s=|]*(.*)$")
    rows: List[List[Optional[float]]] = []
    headed = False
    for line in text.split("\n"):
        if re.search(r"\bYield\b.*\bMoist|^\W*Line\b.*\bYield\b|\bN\s+Yield\b", line):
            headed, rows = True, []
        found = row.search(line)
        if found:
            rows.append(_cells(found.group(1)))
            continue
        mean = re.search(r"(?:^|\s)[XA]R\s*=[\s=|]*(.*)$", line)
        if not mean or not headed:
            continue
        headed = False
        printed = _cells(mean.group(1))
        if len(printed) < 4 or not printed[0] or printed[0] != int(printed[0]):
            continue
        n, out = int(printed[0]), {}
        if sum(r[0] for r in rows if r and r[0] and r[0] == int(r[0]) and len(r) > 3) > n:
            continue  # more tests in the rows than in the mean: the count was misread
        for k, code, limit in ((1, "gca_yield", 60), (2, "gca_moisture", 8), (3, "gca_test_weight", 8)):
            if printed[k] is None or abs(printed[k]) > limit:
                continue
            pairs = [(r[0], r[k]) for r in rows if len(r) > 3 and r[0] and r[k] is not None and r[0] == int(r[0])]
            total = sum(w for w, _ in pairs)
            worked = sum(w * v for w, v in pairs) / total if total else None
            proven = total == n and abs(worked - printed[k]) < 0.02 + 0.005 * abs(printed[k])
            out[code] = (printed[k], n, proven)
        if out:
            return out
    return {}


_TRIAL_ROW = re.compile(r"(\w* ?Hyb\w+ ?\S{0,3}|\b[A-Z][A-Z0-9-]{4,}[A-Z0-9])\W+(\d{2,3}[.,]?\d\b)")


def hybrid_trials(text: str) -> List[dict]:
    """KWS and Limagrain field trials: experimental hybrids of the line against check hybrids.

    A row counts only when yield divided by moisture gives the printed ratio.
    """
    trials, current = [], None
    for line in text.split("\n"):
        if re.search(r"(?:Comparative Data|Overall [Cc]omparisons?)", line):
            reps = re.search(r"(\d+) reps", line)
            year = re.search(r"\b(20[012]\d)\b|Year (\d)", line)
            if current is None or current["printed"]:
                current = {"reps": 0, "year": "", "printed": 0, "rows": []}
                trials.append(current)
            if reps:
                current["reps"] = int(reps.group(1))
            if year:
                current["year"] = year.group(1) or "year " + year.group(2)
            continue
        if current is None:
            continue
        found = _TRIAL_ROW.search(line)
        if not found:
            continue
        current["printed"] += 1
        # Every column has one decimal, so a lost point can be put back and checked.
        tokens = [re.sub(r"\D", "", t.translate(_LETTER_FOR_DIGIT)) for t in line[found.start(2):].split()]
        cells = [int(t) / 10 for t in tokens if t][:4]
        if len(cells) < 4 or not cells[1] or abs(cells[0] / cells[1] - cells[2]) > 0.11 or not 45 <= cells[3] <= 66:
            continue
        current["rows"].append((found.group(1), cells[0], cells[1], cells[3]))
    return trials


_HYBRID_ROW = (("yield", r"Yield(?: \(bu/ac\))?", 60, 330), ("moisture", r"Moist(?:ure)?(?: \(%\))?", 9, 45),
               ("test_weight", r"(?:[TI]W|Adjusted Test(?: Weight)?(?: \(lbs/bu\))?)", 45, 66))


def paired_hybrid(text: str) -> Dict[str, Reading]:
    """A hybrid of the line beside other hybrids: the first such table that gives yield.

    Syngenta prints value, other hybrid, tests and difference on a row, or one
    hybrid to a row; Mycogen prints one hybrid to a column.
    """
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if re.search(r"Hybrid\b.*\bYield\s+Moist\w*\s+T\w+", line):
            rows = []
            for later in lines[i + 1:i + 8]:
                cells = _cells(re.sub(r"^\W*(?:\w{1,2}\s+)?(?:Hybrid ?\S{0,2}|w/ ?\S+|#? ?Expts|Diff?)", " ", later))
                if len(cells) >= 3 and None not in cells[:3]:
                    rows.append(cells)
            if len(rows) >= 2 and all(60 <= r[0] <= 330 and 9 <= r[1] <= 45 and 45 <= r[2] <= 66 for r in rows[:2]):
                return {code: Reading(code, rows[0][k], IN_HYBRIDS, "other hybrid %g" % rows[1][k])
                        for k, code in enumerate(("yield", "moisture", "test_weight"))}
    out: Dict[str, Reading] = {}
    for line in lines:
        for code, label, low, high in _HYBRID_ROW:
            found = re.search(r"(?:^|\s{2,}|^\W*\w{1,2}\s)" + label + r"\s+(.*)$", line)
            if not found or code in out or code != "yield" and "yield" not in out:
                continue
            cells = _cells(found.group(1))
            values = []
            for cell in cells:
                if cell is None or not low <= cell <= high:
                    break
                values.append(cell)
            if len(values) > 2 and values[-1] % 5 == 0 and values[-1] <= 65:
                values.pop()  # the line number in the margin
            if len(values) >= 2:
                paired = "(bu" not in line and len(cells) >= 4 and None not in cells[:4]
                if paired and abs(abs(values[0] - values[1]) - abs(cells[3])) <= 0.35:
                    values = values[:2]
                elif "(bu" not in line and code == "yield":
                    continue
                noun = "other hybrid" if len(values) == 2 else "other hybrids"
                out[code] = Reading(code, values[0], IN_HYBRIDS, noun + " " + ", ".join("%g" % v for v in values[1:4]))
    return out


def _trial_means(readings: Sequence[str]) -> List[Reading]:
    """Average of the line's experimental hybrids, beside the average of the checks grown with them."""
    trials: Dict[tuple, Dict[tuple, dict]] = defaultdict(dict)
    printed: Dict[tuple, int] = defaultdict(int)
    for text in readings:
        for trial in hybrid_trials(text):
            if not trial["year"] or not trial["reps"]:
                continue
            key = trial["year"], trial["reps"]
            table, printed[key] = trials[key], max(printed[key], trial["printed"])
            for label, grain, water, weight in trial["rows"]:
                row = table.setdefault(
                    (grain, water), {"own": False, "check": False, "weight": defaultdict(int)})
                own = bool(re.search(r"xper|perim|mental|\bt?al Hyb", label))
                row["own"] |= own
                row["check"] |= not own and bool(re.search(r"ontr|ntrol|\br?ol Hyb|[A-Z]{1,3}\d{2}", label))
                row["weight"][weight] += 1
    own, checks = [], []
    for key, rows in list(trials.items()):
        # A caption misread once makes a second copy of part of a trial.
        if any(rows.keys() <= other.keys() for k, other in trials.items() if k != key and k in trials):
            del trials[key]
    for key, rows in trials.items():
        rows = {k: r for k, r in rows.items() if r["own"] != r["check"]}
        mine = [k for k, r in rows.items() if r["own"]]
        others = [k for k, r in rows.items() if r["check"]]
        if not mine or not others or len(rows) < printed[key]:
            return []  # an average that skips a trial is not the patent's
        own.append([mean(c) for c in zip(*mine)])
        checks.append([mean(c) for c in zip(*others)])
    if not own:
        return []
    note = "check hybrids %.1f, " + ("%d trials" % len(own) if len(own) > 1 else "1 trial")
    return [Reading(code, round(mean(t[k] for t in own), 1), IN_HYBRIDS, note % mean(t[k] for t in checks),
                    "Experimental hybrids against check hybrids")
            for k, code in enumerate(("yield", "moisture"))]


def _follows(code: str, line: str) -> bool:
    """Whether the number stands right behind the label, with no neighbouring text between."""
    labels = [label for label, c, *_ in _LOOSE if c == code]
    if code.startswith(("days_", "gdu_")):
        labels = [_FLOWER]
    return any(re.match(r"[\W\d.]*\d", re.sub(r"\([^)]*\)", " ", line[found.end():]))
               for label in labels for found in label.finditer(line))


def _both_ways(code: str, value: float, line: str, tables: list, printed: list, ways: Sequence[str]) -> bool:
    """Whether whole pages and halves tell the same story, as far as both tell one."""
    if len(set(ways)) < 2:
        return True

    def shows(way):
        return any(value in seen[code] for seen, w in zip(printed, ways) if w == way)

    if shows("halves"):
        return shows("whole") or not any(code in t for t, w in zip(tables, ways) if w == "whole")
    silent = not any(seen[code] for seen, w in zip(printed, ways) if w == "halves")
    return silent and _follows(code, line)


def agreed(readings: Sequence[str], name: str, ways: Sequence[str] = ()) -> Tuple[List[Reading], Dict[str, list]]:
    """Values that hold up across several independent readings of the same pages.

    A value is kept when a second reading prints it after the same label, or, for
    a combining ability, when the table's rows average to it. If two different
    values pass, neither is kept. ``ways`` says how each reading was made ("whole"
    page or "halves"): whole pages run the two columns together the same way each
    time, so a value the halves contradict is not kept, nor one only whole pages
    show with other words before it. Also returns what was left out, for a look by eye.
    """
    out: List[Reading] = []
    open_: Dict[str, list] = {}
    tables = [line_traits(t, name) for t in readings]
    printed = [candidates(t) for t in readings]
    for code in sorted({c for t in tables for c in t}):
        votes: Dict[float, int] = defaultdict(int)
        for i, table in enumerate(tables):
            if code in table and any(table[code][0] in seen[code] for j, seen in enumerate(printed) if j != i):
                votes[table[code][0]] += 1
        first = {t[code][0]: t[code][1] for t in reversed(tables) if code in t}
        ranked = sorted(votes, key=votes.get, reverse=True)
        if ranked and (len(ranked) == 1 or votes[ranked[0]] >= 2 * votes[ranked[1]]) and _both_ways(
                code, ranked[0], first[ranked[0]], tables, printed, ways):
            out.append(Reading(code, ranked[0], excerpt=first[ranked[0]]))
        else:
            open_[code] = [t[code][0] if code in t else None for t in tables]

    abilities = [combining_ability(t, name) for t in readings]
    for code in ("gca_yield", "gca_moisture", "gca_test_weight"):
        found = [a[code] for a in abilities if code in a]
        proven = {f[:2] for f in found if f[2]}
        same = {f[:2] for f in found if sum(g[:2] == f[:2] for g in found) > 1}
        good = proven or same
        if len(good) == 1:
            value, tests = good.pop()
            out.append(Reading(code, value, COMBINING, "%d tests" % tests, "XR, the mean over tests"))
        elif found:
            open_[code] = found

    trial = _trial_means(readings)
    pairs = [paired_hybrid(t) for t in readings]
    for code in ("yield", "moisture", "test_weight"):
        if any(r.code == code for r in trial):
            continue
        found = [p[code] for p in pairs if code in p]
        # The first other hybrid must agree too, so a slipped column cannot pass.
        keys = [(r.value, re.findall(r"[\d.]+", r.comparator)[0]) for r in found]
        same = {k for k in keys if keys.count(k) > 1}
        if len(same) == 1:
            key = same.pop()
            pick = [r for r, k in zip(found, keys) if k == key]
            both = [r for r in pick if sum(q.comparator == r.comparator for q in pick) > 1]
            value, other = key
            note = both[0].comparator if both else "other hybrid " + other
            out.append(Reading(code, value, IN_HYBRIDS, note, "One hybrid of the line beside others"))
        elif found:
            open_["hybrid " + code] = [(r.value, r.comparator) for r in found]
    out.extend(trial)

    own = {r.code: r.value for r in out if not r.environment}
    for longer, shorter in (("plant_height", "ear_height"), ("tassel_length", "tassel_spike_length"),
                            ("ear_diameter", "cob_diameter")):
        if longer in own and shorter in own and own[longer] <= own[shorter]:
            open_[longer], open_[shorter] = [own[longer]], [own[shorter]]
            out = [r for r in out if r.environment or r.code not in (longer, shorter)]
    return out, open_
