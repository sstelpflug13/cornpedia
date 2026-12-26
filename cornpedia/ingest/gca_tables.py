"""Combining ability of an inbred line as Pioneer prints it in the line's own patent.

Two forms: up to about 2013 a "General combining ability report", each trait as the
mean of the line's hybrids and as a percent of the trial mean ("% MN"); after that
"BLUP breeding values", one predicted value per trait for hybrids with the line.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Dict, List, NamedTuple, Sequence, Tuple

# Pioneer's code: trait, lowest and highest believable value on the printed scale, how to reach the common scale.
# Pioneer rates 9 as best already. It prints the percent of plants NOT lodged or snapped, and BLUP heights in inches.
CODES = {
    "YIELD": ("yield", 90, 290, "same"), "MST": ("moisture", 12, 35, "same"), "TSTWT": ("test_weight", 48, 64, "same"),
    "STLPCN": ("stalk_lodging", 40, 100, "not"), "STKLDG": ("stalk_lodging", 40, 100, "not"),
    "STLLPN": ("late_stalk_lodging", 20, 100, "not"),
    "LRTLPN": ("root_lodging", 20, 100, "not"), "ERTLPN": ("early_root_lodging", 20, 100, "not"),
    "BRTSTK": ("brittle_snap", 40, 100, "not"), "PLTHT": ("plant_height", 60, 150, "inches"),
    "EARHT": ("ear_height", 20, 80, "inches"), "GDUSHD": ("gdu_pollen", 90, 170, "tens"), "GDUSLK": ("gdu_silk", 90, 170, "tens"),
    "STAGRN": ("stay_green", 1, 9, "same"), "GLFSPT": ("gls", 1, 9, "same"), "NLFBLT": ("nlb", 1, 9, "same"),
    "SLFBLT": ("slb", 1, 9, "same"), "GOSWLT": ("goss_wilt", 1, 9, "same"), "ANTROT": ("anthracnose", 1, 9, "same"),
    "FUSERS": ("fusarium_ear_rot", 1, 9, "same"), "GIBERS": ("gibberella_ear_rot", 1, 9, "same"),
    "GIBROT": ("gibberella_stalk_rot", 1, 9, "same"), "DIPERS": ("diplodia", 1, 9, "same"),
    "COMRST": ("common_rust", 1, 9, "same"), "SOURST": ("southern_rust", 1, 9, "same"), "EYESPT": ("eyespot", 1, 9, "same"),
    "HDSMT": ("head_smut", 40, 100, "same"),
}
_LOOK = str.maketrans("0158|", "OISBI")
_BY_LOOK = {code.translate(_LOOK): code for code in CODES}


class Ability(NamedTuple):
    form: str      # "blup", "percent" (of the trial mean) or "mean"
    trait: str
    value: float   # on the common scale; a percent of the trial mean as printed
    reps: int


def _code(token: str) -> str:
    return _BY_LOOK.get(re.sub(r"[^A-Z0-9|]", "", token.upper()).translate(_LOOK), "")


def common(how: str, value: float) -> float:
    return round({"same": value, "not": 100 - value, "inches": value * 2.54, "tens": value * 10}[how], 1)


def _number(token: str, low: float, high: float) -> float:
    """BLUPs are printed with one decimal, so one read without a point has lost it."""
    token = token.strip("'\"‘’“”*:;,.").replace(",", ".")
    if re.fullmatch(r"\d{2,4}", token):
        token = token[:-1] + "." + token[-1]
    if not re.fullmatch(r"\d{1,3}\.\d", token):
        return 0
    return float(token) if low <= float(token) <= high else 0


def blups(pages: Sequence[Sequence[str]]) -> Counter:
    """(trait code, value) and how many readings show it. ``pages`` are readings, each a list of lines."""
    votes: Counter = Counter()
    for lines in pages:
        if not any(re.search(r"(?i)BLUP", l) and re.search(r"(?i)breeding|value|weighted", l) for l in lines):
            continue
        seen = set()
        for line in lines:
            tokens = line.split()
            for name, value in zip(tokens, tokens[1:]):
                code = _code(name)
                if code:
                    found = _number(value, *CODES[code][1:3])
                    if found:
                        seen.add((code, found))
        votes.update(seen)
    return votes


_REPORT = re.compile(r"\b([A-Z][A-Z0-9|]{2,6})\b[^A-Z\n]{0,3}((?:(?!\b(?:Mean|Reps|Loc?s|Years)\b).){0,28}?)(ABS|% ?MN) \W?(Mean|Reps)\W+(\d+(?:[.,]\d)?)\b")


def reports(pages: Sequence[Sequence[str]]) -> Dict[Tuple[str, str], Dict[str, Counter]]:
    """(trait code, "percent" or "mean"): readings of its mean and of its number of plots."""
    votes: Dict[Tuple[str, str], Dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for lines in pages:
        for line in lines:
            for name, _, how, what, value in _REPORT.findall(line):
                code = _code(name)
                if code:
                    votes[code, "mean" if how == "ABS" else "percent"][what][float(value.replace(",", "."))] += 1
    return votes


def abilities(pages: Sequence[Sequence[str]]) -> List[Ability]:
    """What a patent prints for its line. A value counts when most readings of the page agree on it."""
    out = []
    found: Dict[str, Counter] = defaultdict(Counter)
    for (code, value), n in blups(pages).items():
        found[code][value] += n
    for code, seen in found.items():
        (value, n), rest = seen.most_common(1)[0], seen.most_common(2)[1:]
        if n >= 2 and not (rest and rest[0][1] == n):
            out.append(Ability("blup", CODES[code][0], common(CODES[code][3], value), 0))
    for (code, form), seen in reports(pages).items():
        trait, low, high, how = CODES[code]
        ranked = seen["Mean"].most_common(2)
        if not ranked or ranked[0][1] < 2 or len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
            continue
        value, reps = ranked[0][0], seen["Reps"].most_common(1)
        if form == "percent" and not (80 if trait in ("test_weight", "yield") else 60) <= value <= 160:
            continue
        if form == "mean":
            if how in ("inches", "tens") and trait.endswith("height"):
                low, high = 150, 400  # the report has them in cm
            if not low <= value <= high:
                continue
            value = value if trait.endswith("height") else common(how, value)
        out.append(Ability(form, trait, value, int(reps[0][0]) if reps else 0))
    kept = {}
    for a in out:
        kept.setdefault((a.form, a.trait), a)
    return sorted(kept.values())


class Pair(NamedTuple):
    """Two lines crossed to the same testers in the same trials, and the mean yield of their hybrids."""
    one: str
    two: str
    yield_one: float
    yield_two: float
    reps: int


def tester_pairs(pages: Sequence[Sequence[str]], line: str, known) -> List[Pair]:
    """Pioneer's "Average inbred by tester performance" tables. ``known`` turns a printed name into a line's, or "".

    Yield is printed in bushels and beside it in percent of the trial mean. It counts when both rows,
    the printed difference and the percents agree.
    """
    votes: Counter = Counter()
    for lines in pages:
        inside = 0
        rows: List[tuple] = []
        reps: List[float] = []
        for text in lines:
            if re.search(r"(?i)by tester perf|same inbred tester", text):
                inside, rows = 30, []
            elif re.search(r"(?i)variety ?#|hybrid combination", text):
                inside = 0
            if not inside:
                continue
            inside -= 1
            tokens = re.sub(r"[«*:=~|—]|\bMEAN WTS\b", " ", text).split()
            numbers = [float(t) for t in tokens if re.fullmatch(r"\d{1,4}", t)]
            if re.search(r"(?i)\brep", text):
                reps, rows = numbers, []
                continue
            name = known(tokens[0]) if tokens else ""
            if name and len(numbers) >= 3:
                rows.append((name, numbers))
            elif re.match(r"(?i)\W*DIFF", text) and len(rows) == 2 and rows[0][0] != rows[1][0] and line in (rows[0][0], rows[1][0]):
                (one, a), (two, b) = rows
                for k in range(min(3, len(a) - 1, len(b) - 1, len(numbers))):
                    if min(a[k], b[k]) >= 100 and max(a[k], b[k]) >= 122 and max(a[k], b[k]) <= 240 and abs(a[k] - b[k]) <= 50 \
                            and abs(abs(a[k] - b[k]) - numbers[k]) <= 1 and 60 <= min(a[k + 1], b[k + 1]) <= max(a[k + 1], b[k + 1]) <= 130 \
                            and abs(a[k] / b[k] - a[k + 1] / b[k + 1]) <= 0.02:
                        votes[one, two, a[k], b[k], int(reps[k]) if len(reps) == len(a) else 0] += 1
                        break
                rows = []
    best: Dict[tuple, Tuple[int, Pair]] = {}
    for found, n in votes.items():
        pair = Pair(*found)
        if n > best.get(pair[:2], (0,))[0]:
            best[pair[:2]] = n, pair
    return sorted(pair for _, pair in best.values())
