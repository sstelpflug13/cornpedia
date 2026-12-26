"""Read trait values off the description form (Exhibit C) of a USDA PVP certificate.

Most certificates are scans, so each form page is read several ways: the whole page up to four
times, then each answer's digits cut out of the picture and read on their own
(scripts/read_pvp_certificates.py). A number counts when both kinds of reading give it: two
readings of the same whole page often share a mistake. These layouts are handled:

* 1974 to about 1993: one digit to a box, "| 1 | 8 | 6 | CM. HEIGHT (To tassel tip)"
* Pioneer about 1989 to 1994: "Plant height (to tassel tip): 195 cm"
* 1992 to about 2018: the number before the name, "194.6 cm Plant Height", comparison line on the right
* from about 2019: an electronic form, the answer on the line below the question
* a few of 2019: a printed list, "cm Ear Height cm Ear Height 94.3 Exhibit C"

On the 2009 to 2018 form the days and heat units to flowering often stand alone at the foot of a
page of instructions, which got one reading only. ``lone_maturity`` reads those pages; the caller
says what confirms a value (scripts/read_pvp_certificates.py).
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

PLAIN = ("raw", "clean", "left", "right")

# code: (label on the 1992 and later forms, unit as printed, low, high, whole numbers only)
_AFTER = {
    "plant_height": (r"plant height", "cm", 80, 330),
    "ear_height": (r"ear height", "cm", 20, 180),
    "internode_length": (r"length of top ear", "cm", 6, 30),
    "leaf_width": (r"width of ear node", "cm", 4, 15),
    "leaf_length": (r"length of ear node", "cm", 35, 120),
    "tassel_branches": (r"number of (?:primary|secondary)? ?lateral br", "count", 0, 40),
    "tassel_length": (r"tassel length", "cm", 15, 80),
    "tassel_peduncle_length": (r"(?:tassel )?peduncle length", "cm", 1, 40),
    "tassel_spike_length": (r"tassel central spike", "cm", 5, 50),
    "husk_extension": (r"husk extension(?!.*(?:=|short))", "cm", 0, 20),
    "husk_leaf_length": (r"husk leaf length", "cm", 5, 40),
    "ear_length": (r"ear length", "cm", 6, 28),
    "ear_diameter": (r"ear diameter", "mm", 22, 65),
    "ear_weight": (r"ear weight", "gm", 20, 320),
    "kernel_rows": (r"number of kernel rows", "count", 8, 26),
    "kernels_per_row": (r"number of kernels per row", "count", 8, 50),
    "shank_length": (r"shank length", "cm", 2, 35),
    "kernel_length": (r"kernel length", "mm", 6, 16),
    "kernel_width": (r"kernel width", "mm", 4, 13),
    "kernel_thickness": (r"kernel thick", "mm", 2.5, 9),
    "kernel_weight_100": (r"weight per 100", "gm", 10, 50),
    "cob_diameter": (r"cob diameter", "mm", 14, 42),
}
# code: (label on the boxed form, boxes, unit, low, high)
_BOXED = {
    "days_to_silk": (r"days from emergence to 50", 2, "days", 40, 99),
    "plant_height": (r"cm\W* ?height", 3, "cm", 80, 330),
    "ear_height": (r"cm\W* ?ear height", 3, "cm", 20, 180),
    "internode_length": (r"cm\W* ?length of top ear", 2, "cm", 6, 30),
    "leaf_width": (r"cm\W* ?widest point", 2, "cm", 4, 15),
    "leaf_length": (r"cm\W* ?ear node leaf", 3, "cm", 35, 120),
    "tassel_branches": (r"number of lateral br", 2, "count", 1, 40),
    "tassel_peduncle_length": (r"cm\W* ?from top leaf to basal", 2, "cm", 1, 40),
    "ear_length": (r"cm\W* ?length(?! of)", 2, "cm", 6, 28),
    "ear_diameter": (r"mm\W* ?mid-? ?point", 2, "mm", 22, 65),
    "ear_weight": (r"gm\W* ?weight", 3, "gm", 20, 320),
    "shank_length": (r"cm\W* ?long", 2, "cm", 2, 35),
    "kernel_length": (r"mm\W* ?long", 2, "mm", 6, 16),
    "kernel_width": (r"mm\W* ?wide", 2, "mm", 4, 13),
    "kernel_thickness": (r"mm\W* ?thick", 2, "mm", 3, 9),
    "kernel_weight_100": (r"gm\W* ?w(?:eigh)?t.{0,3} ?(?:per )?/? ?100", 2, "gm", 10, 50),
    "cob_diameter": (r"mm\W* ?diameter at mid", 2, "mm", 14, 42),
}
# code: (section of Pioneer's typed description, label)
_TYPED = {
    "gdu_pollen": ("", r"heat units? shed", "GDU", 800, 2100),
    "gdu_silk": ("", r"heat units? silk", "GDU", 800, 2100),
    "plant_height": ("", r"plant height \(to tassel tip\)", "cm", 80, 330),
    "ear_height": ("", r"ear height \(to base of top ear\)", "cm", 20, 180),
    "internode_length": ("", r"length of top ear internode", "cm", 6, 30),
    "leaf_length": ("", r"length \(ear node leaf\)", "cm", 35, 120),
    "leaf_width": ("", r"width \(widest point, ear node leaf\)", "cm", 4, 15),
    "tassel_branches": ("", r"number (?:of )?lateral branches", "count", 0, 40),
    "tassel_peduncle_length": ("", r"peduncle length \([^)]*\)", "cm", 1, 40),
    "ear_length": ("ear", r"length", "cm", 6, 28),
    "ear_weight": ("ear", r"weight", "gm", 20, 320),
    "ear_diameter": ("ear", r"mid-?point diameter", "mm", 22, 65),
    "kernel_rows": ("ear", r"kernel rows:.*number", "count", 8, 26),
    "shank_length": ("ear", r"shank length", "cm", 2, 35),
    "kernel_length": ("kernel", r"length", "mm", 6, 16),
    "kernel_width": ("kernel", r"width", "mm", 4, 13),
    "kernel_thickness": ("kernel", r"thick(?:ness)?", "mm", 3, 9),
    "kernel_weight_100": ("kernel", r"gm wt/100 seeds \(unsized\)", "gm", 10, 50),
    "cob_diameter": ("cob", r"diameter at mid-?point", "mm", 14, 42),
}
_RATED = {
    "common_rust": r"common rust", "common_smut": r"common smut", "eyespot": r"eyespot",
    "goss_wilt": r"gr?os+.{0,2}s? wilt", "gls": r"gr[ae]y leaf spot", "nlb": r"northern leaf bl",
    "slb": r"southern leaf bl", "southern_rust": r"southern rust", "stewarts_wilt": r"stewart.{0,2}s? wilt",
    "cln": r"(?:corn )?lethal necrosis", "head_smut": r"head smut", "mdmv": r"maize dwarf mosaic",
    "anthracnose": r"anthracnose stalk rot", "aspergillus_ear_rot": r"aspergillus ear",
    "diplodia": r"diplodia ear", "fusarium_ear_rot": r"fusarium ear", "gibberella_ear_rot": r"gibberella ear",
}
# the cut-out rows start at the last words of a disease's name, so they are told by the pathogen
_PATHOGEN = {
    "common_rust": r"rust.*sorghi", "southern_rust": r"rust.*polysora", "common_smut": r"smut.*(?:ustilago|maydis)",
    "head_smut": r"smut.*(?:sphacel|reilian)", "eyespot": r"eyespot", "goss_wilt": r"wilt.*(?:clavib|nebr)",
    "stewarts_wilt": r"wilt.*(?:erwinia|stewar|pantoea)", "gls": r"leaf spot.*(?:cercos|zeae)",
    "nlb": r"leaf bl.*(?:exser|turcic)", "slb": r"leaf bl.*(?:bipol|maydis)", "cln": r"necrosis",
    "mdmv": r"(?:dwarf )?mosaic", "anthracnose": r"stalk rot.*colleto", "diplodia": r"ear .*rot.*(?:stenoc|diplod)",
    "fusarium_ear_rot": r"ear .*rot.*fusar", "gibberella_ear_rot": r"ear .*rot.*gibber",
    "aspergillus_ear_rot": r"ear .*rot.*aspergillus",
}
_START = re.compile(r"objective description of|variety description information|exhibit (?:no\. )?c\b", re.I)

Value = Tuple[float, str]


def _digits(text: str) -> str:
    return re.sub(r"\D", "", re.sub(r"(?<=[\d\s|])[oO](?=[\d\s|.])", "0", text))


def _before(text: str) -> Optional[float]:
    """The number that ends this text; typists put one digit on each dash, "2 4 5.8"."""
    text = re.sub(r"[_*—~|\[\]{}()'‘’\"“”:;]", " ", text).rstrip(" .,-")
    text = re.sub(r"(?<=[\d ])[oO](?= ?[\d.])", "0", text)
    text = re.sub(r"(?<=[ ])[iIl](?= [\d ]+\.?\d)", "1", text)
    whole = re.search(r"(?<![\d.])((?:\d ?){1,4})(?:\. ?(\d{1,2}))?$", text)
    if not whole or re.search(r"\d\.\s*$", text[:whole.start()]):
        return None
    return float(whole.group(1).replace(" ", "") + "." + (whole.group(2) or "0"))


def _heat(text: str) -> Optional[Tuple[Optional[float], Optional[float]]]:
    """Days and heat units standing before "From emergence to 50% of plants in silk"."""
    text = re.sub(r"[_*—~|\[\]{}()'‘’\"“”:;=]", " ", text)
    text = re.sub(r"(?<=[\d ])[oO](?= ?[\d.])", "0", text)
    m = re.search(r"(?<!\d)(0? ?\d ?\d)\s{1,}((?:\d[ .,-]{0,2}){4,6})\s*$", text)
    if not m:
        return None
    days, units = int(_digits(m.group(1))), _digits(m.group(2))
    units = units.lstrip("0")
    heat = int(units) / 10 if len(units) == 5 else float(units) if len(units) == 4 else None
    return (days if 40 <= days <= 99 else None, heat if heat and 800 <= heat <= 2100 else None)


def _value_first(text: str) -> Dict[str, Value]:
    out: Dict[str, Value] = {}
    for line in text.splitlines():
        m = re.match(r"(.{0,70}?)fr[oa][mn]{1,2} (emergence|planting) t[oa] 50% of plants in (silk|pollen)", line, re.I)
        if m:
            got = _heat(m.group(1))
            for code, value in zip(("days_to_" + m.group(3).lower(), "gdu_" + m.group(3).lower()), got or ()):
                if value:
                    out.setdefault(code, (value, "from " + m.group(2).lower()))
            continue
        for code, (label, unit, low, high) in _AFTER.items():
            if code in out or not re.search(label, line, re.I):
                continue
            m = re.match(r"([^A-Za-z]{0,45}?(?:[oOiIl][^A-Za-z]{1,8}){0,2}[^A-Za-z]*?)"
                         r"(?:(cm|om|em|mmm?|mn|m|gm|gn|g|qm)\b\.? ?)?\s*(?:" + label + ")", line, re.I)
            if not m:
                continue
            value = _before(m.group(1))
            if value is not None and low <= value <= high:
                out[code] = (value, unit)
        for code, label in _RATED.items():
            m = re.match(r"[^A-Za-z\d]{0,14}([1-9])[_., ]*\s" + label, line, re.I)
            if m and code not in out:
                out[code] = (float(m.group(1)), "score")
    return out


def _boxed(text: str) -> Dict[str, Value]:
    out: Dict[str, Value] = {}
    for line in text.splitlines():
        for code, (label, boxes, unit, low, high) in _BOXED.items():
            for m in re.finditer(label, line, re.I):
                before = re.search(r"((?:[\doO]|[\s|\[\](){}!.,:;/\\'‘’_—-])+)$", line[: m.start()])
                got = _digits(before.group(1)[-34:]) if before else ""
                if len(got) == boxes and low <= int(got) <= high and code not in out:
                    out[code] = (float(got), unit)
        m = re.search(r"((?:[\doO][\s|\[\](){}!.,:;/\\'‘’_—-]*){4})heat units", line, re.I)
        if m and "PLANTS IN SILK" in line.upper():
            got = int(_digits(m.group(1)) or 0)
            if 800 <= got <= 2100:
                out.setdefault("gdu_silk", (float(got), "from emergence"))
    return out


def _typed(text: str) -> Dict[str, Value]:
    out: Dict[str, Value] = {}
    section = ""
    for line in text.splitlines():
        head = re.match(r"\W*[A-J]\. (Ear|Kernel|Cob|Tassel|Leaf|Plant|Disease|Maturity|Insect)", line, re.I)
        if head:
            section = head.group(1).lower()
        for code, (where, label, unit, low, high) in _TYPED.items():
            if where and where != section:
                continue
            m = re.match(r"\W*" + label + r"\s*[:=]\s*(\d+(?:\.\d+)?)", line, re.I)
            if m and code not in out and low <= float(m.group(1)) <= high:
                out[code] = (float(m.group(1)), unit)
    return out


def _electronic(text: str) -> Dict[str, Value]:
    """The answer stands on the line below; an empty answer leaves the next question there."""
    out: Dict[str, Value] = {}
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    stage = None
    for line, below in zip(lines, lines[1:] + [""]):
        m = re.search(r"from emergence to 50% of plants in (silk|pollen)", line, re.I)
        if m:
            stage = m.group(1).lower()
        elif re.match(r"\d ?\. ", line):
            stage = None
        answer = re.fullmatch(r"(\d{1,4}(?:,\d{3})?(?:\.\d+)?)", below)
        if not answer:
            continue
        value = float(answer.group(1).replace(",", ""))
        if stage and re.match(r"days\b", line, re.I) and 40 <= value <= 99:
            out.setdefault("days_to_" + stage, (value, "from emergence"))
        elif stage and re.match(r"heat units\b", line, re.I) and 800 <= value <= 2100:
            out.setdefault("gdu_" + stage, (value, "from emergence"))
        question = re.sub(r"^\d+ ?\.(?:[a-z]\.)? ?", "", line)
        question = re.sub(r"^(?:cm|mm|gm|g) ", "", question, flags=re.I)
        for code, (label, unit, low, high) in _AFTER.items():
            if re.match(label, question, re.I) and low <= value <= high:
                out.setdefault(code, (value, unit))
        for code, label in _RATED.items():
            if re.match(label, question, re.I) and value in range(1, 10):
                out.setdefault(code, (value, "score"))
    return out


def _electronic_twice(texts: Dict[int, str], forms: Dict[int, Dict[str, str]]) -> Dict[str, Value]:
    """The electronic form from pictures of its pages: what two whole-page readings both give."""
    out: Dict[str, Value] = {}
    for page in sorted(forms):
        plain = re.sub(r"(?m)^(\d+ ?\.)(cm|mm|gm|g)\b", r"\1 \2", texts[page])
        clean = re.sub(r"(?m)^(\d+ ?\.)(cm|mm|gm|g)\b", r"\1 \2", forms[page].get("clean", ""))
        one, other = _electronic(plain), _electronic(clean)
        for code, value in one.items():
            if other.get(code) == value:
                out.setdefault(code, value)
    return out


def _report(text: str) -> Dict[str, Value]:
    """The 2025 report: characteristic, then "17.9 cm Ear Length 14.4", the comparison line last."""
    text = re.sub(r"\s+", " ", text)
    out: Dict[str, Value] = {}
    for code, (label, unit, low, high) in _AFTER.items():
        m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?) (?:(?:cm|mm|gm|g) )?" + label, text, re.I)
        if m and low <= float(m.group(1)) <= high:
            out[code] = (float(m.group(1)), unit)
    return out


def _survey(text: str) -> Dict[str, Value]:
    """The printed list of 2019: name twice, answer, "Exhibit C". Long names are cut off, so the two
    flowering rows look alike; the list is in alphabetical order, pollen before silk."""
    out: Dict[str, Value] = {}
    flowering = []
    for line in re.sub(r"[ \t]+", " ", text).splitlines():
        m = re.match(r"(.+?) (\d+(?:\.\d+)?) Exhibit C$", line.strip())
        if not m:
            continue
        name, value = m.group(1), float(m.group(2))
        if re.match(r"days-from emergence to 50% of pla", name, re.I):
            flowering.append(value)
            continue
        for code, (label, unit, low, high) in _AFTER.items():
            if re.match(r"(?:(?:cm|mm|gm|g) )?" + label, name, re.I) and low <= value <= high:
                out.setdefault(code, (value, unit))
    if len(flowering) == 2 and all(40 <= v <= 99 for v in flowering):
        for code, value in zip(("days_to_pollen", "days_to_silk"), flowering):
            out[code] = (value, "from emergence")
    return out


def lone_maturity(texts: Dict[int, str], forms: Iterable[int], layers: Dict[int, str]) -> Tuple[Optional[int], Dict[str, Value], Dict[str, Value], set]:
    """Days and heat units on a page just before the form pages that was read only once.

    Gives the page, what it says, what the PDF's own text says, and every (days, heat units) pair
    printed on it, the comparison line's too.
    """
    first = min(own_pages(texts, forms) or forms, default=None)
    for page in (first - 1, first - 2) if first is not None else ():
        lines = [ln for ln in texts.get(page, "").splitlines() if re.search(r"50% of plants in (?:silk|pollen)", ln, re.I)]
        if not lines or page in forms:
            continue

        def flowering(text: str) -> Dict[str, Value]:
            return {c: v for c, v in _value_first(text).items() if c.startswith(("days_to_", "gdu_"))}

        pairs = set()
        for line in lines:
            m = re.search(r"plants in (?:silk|pollen)\W+(\d{2,3})[\s_|—-]+(\d{4}(?:[.-]\d)?)\b", line, re.I)
            if m:
                pairs.add((float(m.group(1)), float(m.group(2).replace("-", "."))))
        return page, flowering(texts[page]), flowering(layers.get(page, "")), pairs
    return None, {}, {}, set()


def layout(text: str) -> str:
    if re.search(r"official dus report", text, re.I) and re.search(r"text answer", text, re.I):
        return "report"
    if re.search(r"question name text answer exhibit c", re.sub(r"\s+", " ", text), re.I):
        return "survey"
    if re.search(r"application number: \d{9}", text, re.I) and re.search(r"report generated", text, re.I):
        return "electronic"
    if re.search(r"variety description information|region best adapted: ", text, re.I):
        return "typed"
    if re.search(r"form (?:gr|lpgs|ls)-?.?470-28|50% of plants in silk\b.*heat units|cm\W* ?height \(to tassel", text, re.I) or (
        re.search(r"1 ?= ?\w+.*2 ?= ?\w+", text) and re.search(r"mm\W* ?mid|from top leaf to basal|kernel \(dried\).*|mm\W* ?wide", text, re.I)
        and not re.search(r"munsell|sample size", text, re.I)):
        return "boxed"
    return "value first"


_READERS = {"electronic": _electronic, "typed": _typed, "boxed": _boxed, "value first": _value_first}


def own_pages(texts: Dict[int, str], form_pages: Iterable[int]) -> List[int]:
    """The pages of the applicant's own form.

    Some certificates add another line's form as evidence, so stop where a second form begins.
    """
    pages = sorted(form_pages)
    told = [p for p in pages if re.search(r"INSTRUCTIONS\W+(?:\S+\W+)?Please read|INSTRUCTIONS \(CONTINUED\)", texts[p][:900])]
    if told:  # the blank form's own instructions stand in front of the filled one
        pages = [p for p in pages if p > told[-1]]
        return pages[:6] if len(pages) <= 6 else [p for p in pages if p <= pages[0] + 5]
    starts = [p for p in pages if re.search(r"objective description of|variety description information", texts[p], re.I)]
    if not starts:
        starts = [p for p in pages if _START.search(texts[p])][:1]
    begun = [p for p in pages if re.search(r"application variety data", texts[p], re.I)]
    if begun and (not starts or begun[0] < starts[0]):
        starts = [begun[0]] + [p for p in starts if p > begun[0]]  # the heading itself was not legible
    if not starts:
        return []
    end = starts[1] if len(starts) > 1 else 10 ** 6
    return [p for p in pages if starts[0] <= p < end and p <= starts[0] + 6]


def _same(value: float, digits: str) -> bool:
    """Whether cut-out digits spell this value, decimal point aside."""
    spelled = f"{value:.2f}".replace(".", "").rstrip("0")
    return bool(spelled) and digits.lstrip("0").rstrip("0") == spelled.lstrip("0")


def _short_of(digits: str, value: float) -> bool:
    """Whether the cut-out only lost a digit of this value, as when one touches the unit beside it."""
    spelled = f"{value:g}".replace(".", "")
    rest = iter(spelled)
    return 0 < len(digits) < len(spelled) and all(d in rest for d in digits)


def _spelled(value: float) -> str:
    return f"{value:g}".replace(".", "")


def _doubted(value: float, seen: Iterable[str]) -> bool:
    """Whether the page readings speak against this value.

    ``seen`` holds the digits each whole-page reading has before the label, plausible or not. A
    faint first digit is the usual loss (211.5 cut out as 11.5), so a longer reading that contains
    the value always counts against it; any other reading does when none gives the value itself.
    """
    others = [d for d in seen if d and not _same(value, d)]
    if any(_short_of(_spelled(value), float(d) if d.strip("0") else 0.0) for d in others):
        return True
    alone = len(others) == len([d for d in seen if d])
    return alone and any(not _short_of(d, value) for d in others)


def _seen(text: str, table: dict) -> Dict[str, str]:
    """The digits standing before each label, whatever number they make."""
    out: Dict[str, str] = {}
    for line in text.splitlines():
        for code, (label, *_rest) in table.items():
            m = re.search(label, line, re.I) if code not in out else None
            before = re.sub(r"\W*\b(?:cm|om|em|mmm?|mn|m|gm|gn|g|qm)\b\W*$", "", line[:m.start()], flags=re.I) if m else ""
            m = re.search(r"\d(?:[\d .,_|·-]{0,12}\d)?\W*$", before)
            if m:
                out[code] = _digits(m.group(0)).lstrip("0")
    return out


def _placed(digits: str, dotted: str, low: float, high: float) -> Optional[float]:
    """Cut-out digits as a number, when only one place for the decimal point is plausible."""
    if dotted.count(".") == 1 and not dotted.endswith("."):
        value = float(dotted)
        return value if low <= value <= high else None
    fits = [v for v in (float(digits), int(digits) / 10, int(digits) / 100) if low <= v <= high]
    return fits[0] if len(fits) == 1 and fits[0] != int(digits) / 100 else None


def _limits(code: str, table: dict) -> Tuple[str, float, float]:
    return ("score", 1, 9) if code not in table else tuple(table[code][-3:])


def _typed_cuts(rows: List[list]) -> Dict[str, Tuple[List[str], str]]:
    """Cut-out readings by code from the rows of a typed page: (the readings, the pattern seen)."""
    out: Dict[str, Tuple[List[str], str]] = {}
    for text, pattern, readings, *_ in rows:
        m = re.match(r"fr[oa]\w (emergence|planting).*?(silk|pollen)", text, re.I)
        if m and "50%" in text:
            out.setdefault("50%" + m.group(2).lower(), (readings, m.group(1).lower()))
            continue
        for code, (label, *_rest) in _AFTER.items():
            if re.match(label, text, re.I):
                out.setdefault(code, (readings, pattern))
        for code, label in _PATHOGEN.items():
            if re.match(label, text, re.I):
                out.setdefault(code, (readings, pattern))
    return out


def _boxed_cuts(rows: List[list]) -> Dict[str, List[str]]:
    """Cut-out readings by code from a page of boxes, those with a digit for every filled box."""
    out: Dict[str, List[str]] = {}
    silk = [box[1] for *_, match, box in rows if match and match[1] == "days_to_silk" and match[0] > 0.8]
    for size, filled, readings, text, match, box in rows:
        if size == 4:
            code = "gdu_silk" if silk and abs(box[1] - silk[0]) < 40 else None
        else:
            code = match[1] if match and (match[0] >= 0.8 or match[0] >= 0.66 and match[0] - match[2] >= 0.2) else None
        if code == "kernel_rows" and not re.search(r"^\W*num.{0,5}\W*(?:\(?av.*)?$", text, re.I):
            code = None
        if not code or not re.fullmatch(r"\.?x+", filled) or (size == 4 and "." in filled):
            continue
        whole = [r for r in readings if r.isdigit() and len(r) == filled.count("x")]
        out.setdefault(code, whole if len(whole) == 2 else whole + [""])
    return out


def _settle(pages: List[Dict[str, Value]], cuts: Dict[str, Tuple[List[str], str]], table: dict) -> Dict[str, Value]:
    """Values that the whole-page readings and the cut-out digits support together."""
    out: Dict[str, Value] = {}
    for code in {c for r in pages for c in r} | set(cuts):
        votes = Counter(r[code] for r in pages if code in r)
        if code.startswith(("50%", "days_to_", "gdu_")):
            continue
        unit, low, high = _limits(code, table)
        readings, pattern = cuts.get(code, ([], ""))
        spelled = [re.sub(r"\D", "", r) for r in readings]
        if not spelled:
            value, n = votes.most_common(1)[0]
            if n >= 3 and n == sum(votes.values()):
                out[code] = value
            continue
        if votes and code in table:
            value, n = votes.most_common(1)[0]
            if n >= 3 and n == sum(votes.values()) and all(_short_of(d, value[0]) or _same(value[0], d) for d in spelled):
                out[code] = value
                continue
        backed = [(v, n) for v, n in votes.most_common() if any(_same(v[0], d) for d in spelled if d)]
        if len(set(spelled)) == 1 and spelled[0]:
            if len(backed) == 1:
                out[code] = backed[0][0]
            elif not backed and spelled[0] and code in table and max(votes.values(), default=0) < 2:
                value = _placed(spelled[0], readings[0], low, high)
                if value is not None and len(spelled[0]) == pattern.count("9") >= 2:
                    out[code] = (value, unit)
        elif len(backed) == 1 and backed[0][1] >= 2 and backed[0][1] == sum(votes.values()):
            out[code] = backed[0][0]
    for code in set(out) & set(table):
        value, (readings, _) = out[code], cuts.get(code, ([], ""))
        if len(readings) == 2 and readings[0] == readings[1] and re.fullmatch(r"\d+\.\d+", readings[0]):
            dotted = float(readings[0])
            if value[0] == int(value[0]) and value[0] != dotted and _same(dotted, _spelled(value[0])):
                low, high = _limits(code, table)[1:]  # the page reading missed the point: 28 for 2.8
                if low <= dotted <= high:
                    out[code] = (dotted, value[1])
                else:
                    del out[code]
    for stage in ("silk", "pollen"):
        days, heat = "days_to_" + stage, "gdu_" + stage
        votes = Counter((r.get(days), r.get(heat)) for r in pages if heat in r or days in r)
        readings, start = cuts.get("50%" + stage, ([], ""))
        spelled = {re.sub(r"\D", "", r).lstrip("0") for r in readings}
        for (d, h), n in votes.most_common():
            digits = (f"{d[0]:.0f}" if d else "") + (f"{h[0]:.1f}".replace(".", "") if h else "")
            if any(digits.rstrip("0") == s.rstrip("0") for s in spelled if s) or (not spelled and n >= 3 and len(votes) == 1):
                out.update({c: v for c, v in ((days, d), (heat, h)) if v})
                break
        else:
            whole = spelled.pop() if len(spelled) == 1 else ""
            if len(whole) in (6, 7) and 40 <= int(whole[:2]) <= 99:
                units = int(whole[2:]) / (10 if len(whole) == 7 else 1)
                if 800 <= units <= 2100:
                    out[days], out[heat] = (float(whole[:2]), "from " + start), (units, "from " + start)
    return out


def _settle_boxes(pages: List[Dict[str, Value]], cuts: Dict[str, List[str]]) -> Dict[str, Value]:
    out: Dict[str, Value] = {}
    limits = {c: v[-3:] for c, v in _BOXED.items()}
    limits.update(gdu_silk=("from emergence", 800, 2100), kernel_rows=("count", 8, 26))
    for code, readings in cuts.items():
        if code not in limits:
            continue
        unit, low, high = limits[code]
        votes = Counter(r[code][0] for r in pages if code in r)
        seen = {float(d) for d in readings if d and low <= float(d) <= high}
        if len(seen) == 1 and len(set(readings)) == 1:
            value = seen.pop()
            if not any(v != value and n >= 3 for v, n in votes.items()):
                out[code] = (value, "from emergence" if code == "days_to_silk" else unit)
        else:
            backed = [v for v in seen if votes[v]]
            if len(backed) == 1 and votes[backed[0]] == sum(votes.values()):
                out[code] = (backed[0], "from emergence" if code == "days_to_silk" else unit)
    return out


def read_certificate(texts: Dict[int, str], forms: Dict[int, Dict[str, str]], layers: Dict[int, str],
                     cuts: Optional[Dict[int, dict]] = None) -> dict:
    """Trait values by code, with the page each came from and what could not be settled."""
    cuts = cuts or {}
    electronic = "\n".join(layers.get(p, "") for p in sorted(layers))
    if layout(electronic) == "electronic":
        start = re.search(r"exhibit c\s+corn", electronic, re.I)
        text = electronic[start.start():] if start else ""
        text = re.sub(r"Application Number: \d+\s*Report Generated On:.*?Page \d+ of \d\d?", "\n", text, flags=re.S)
        text = re.sub(r"(?m)^(Page \d+ of \d\d)(?=\d ?\.)", "", text)
        return {"layout": "electronic", "values": {c: (*v, None) for c, v in _electronic(text).items()}, "unsettled": []}
    if layout(electronic) == "report":
        return {"layout": "report", "values": {c: (*v, None) for c, v in _report(electronic).items()}, "unsettled": []}
    if layout(electronic) == "survey":
        return {"layout": "survey", "values": {c: (*v, None) for c, v in _survey(electronic).items()}, "unsettled": []}
    if layout("\n".join(texts.values())) == "survey":
        both = [_survey("\n".join(t)) for t in ([texts[p] for p in sorted(forms)], [forms[p].get("clean", "") for p in sorted(forms)])]
        same = {c: (*v, None) for c, v in both[0].items() if both[1].get(c) == v}
        return {"layout": "survey", "values": same, "unsettled": sorted(set(both[0]) - set(same))}
    if layout("\n".join(texts.values())) == "electronic":  # its own text is not legible, so use the page readings
        got = _electronic_twice(texts, forms)
        return {"layout": "electronic", "values": {c: (*v, None) for c, v in got.items()}, "unsettled": []}
    pages = own_pages(texts, forms)
    names = ("raw",) + PLAIN[1:]
    readings = {p: {"raw": texts[p], **{k: v for k, v in forms[p].items() if k in names}} for p in pages}
    kinds = Counter(layout(texts[p]) for p in pages)
    if any(cuts.get(p, {}).get("kind") == "boxed" for p in pages):
        kind = "boxed"
    elif kinds["typed"]:
        kind = "typed"
    else:
        kind = "value first" if pages else "none"
    values: Dict[str, tuple] = {}
    offered = set()
    if kind == "typed":
        # one description runs over the pages, so read it as one text
        whole = {k: "\n".join(readings[p].get(k, "") for p in pages) for k in names}
        got = [_typed(t) for t in whole.values()]
        for code in {c for r in got for c in r}:
            offered.add(code)
            votes = Counter(r[code] for r in got if code in r)
            value, n = votes.most_common(1)[0]
            if n >= 3 and n == sum(votes.values()):
                page = next((p for p in pages if code in _typed("Ear\n" + texts[p])), pages[0])
                values[code] = (*value, page)
    for page in pages if kind != "typed" else []:
        rows = cuts.get(page, {}).get("rows", [])
        if kind == "boxed":
            if cuts.get(page, {}).get("kind") != "boxed":
                continue  # the disease page of this form uses another scale (0 to 2)
            got = [_boxed(t) for t in readings[page].values()]
            cut = _boxed_cuts(rows)
            settled = _settle_boxes(got, cut)
            table = _BOXED
            offered |= {c for c in cut if c in _BOXED or c == "gdu_silk"}
        else:
            got = [_value_first(t) for t in readings[page].values()]
            cut = _typed_cuts(rows)
            settled = _settle(got, cut, _AFTER)
            table = _AFTER
        offered |= {c for r in got for c in r}
        seen = [_seen(t, table) for t in readings[page].values()]
        for code, value in settled.items():
            votes = {r[code][0] for r in got if code in r}
            if code.startswith("days_to_") or code in _RATED or code == "gdu_silk" or code == "gdu_pollen":
                doubt = bool(votes) and votes != {value[0]}  # a single digit read two ways, or days read two ways
            else:
                spelled = [r.get(code, "") for r in seen]
                pointed = kind != "boxed" and re.search(r"9\.9", cut.get(code, ("", ""))[1])
                doubt = _doubted(value[0], spelled) or bool(  # "27" where the picture has a point: 2.7
                    pointed and value[0] == int(value[0]) and _spelled(value[0]) in spelled)
            if doubt:
                continue
            values.setdefault(code, (*value, page))
    return {"layout": kind, "values": values, "unsettled": sorted(offered - set(values)), "pages": pages}
