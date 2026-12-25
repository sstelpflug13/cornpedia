"""Read the trial tables of hybrid patents: the new hybrid beside named hybrids.

Input is the position of every word on a page, read by character recognition
three times (left half, right half, whole page). Four layouts are known:

* paired   Pioneer to about 2014: Variety #1 against Variety #2, with the
           number of locations, the difference and its probability
* blup     Pioneer from about 2012: predicted value and standard error
* selected Bayer: rows of two hybrids and their deviation
* columns  Mycogen: one hybrid to a column

Values are kept as printed and also put on one scale: bushels per acre,
centimetres, percent lodged, and 1 to 9 scores where 9 is best. Pioneer prints
9 as best and percent NOT lodged; Bayer prints 1 as best and percent lodged.
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher, get_close_matches
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

Word = Sequence  # left, width, bottom, confidence, text


class Result(NamedTuple):
    layout: str
    table: str        # the comparison a row belongs to
    entry: str        # hybrid as printed
    own: bool         # the patented hybrid itself
    code: str         # trait as printed
    printed: float
    error: Optional[float] = None
    locations: Optional[int] = None
    proof: str = ""   # "difference" when the table's own arithmetic holds, "clear" when read with its point and high confidence


# Printed code: Cornpedia trait, unit, how to reach the common scale.
_SAME, _TEN, _LEFT, _INCH, _FLIP = "same", "times 10", "100 minus", "inches", "10 minus"
PIONEER = {
    "YIELD": ("yield", "bu/ac", _SAME), "MST": ("moisture", "%", _SAME), "TSTWT": ("test_weight", "lb/bu", _SAME),
    "PLTHT": ("plant_height", "cm", _SAME), "EARHT": ("ear_height", "cm", _SAME),
    "GDUSHD": ("gdu_pollen", "GDU", _TEN), "GDUSLK": ("gdu_silk", "GDU", _TEN),
    "STLPCN": ("stalk_lodging", "%", _LEFT), "STLLPN": ("late_stalk_lodging", "%", _LEFT),
    "LRTLPN": ("root_lodging", "%", _LEFT), "ERTLPN": ("early_root_lodging", "%", _LEFT),
    "BRTSTK": ("brittle_snap", "%", _LEFT), "STAGRN": ("stay_green", "score", _SAME),
    "EGRWTH": ("seedling_vigor", "score", _SAME), "HSKCVR": ("husk_cover", "score", _SAME),
    "GLFSPT": ("gls", "score", _SAME), "NLFBLT": ("nlb", "score", _SAME), "SLFBLT": ("slb", "score", _SAME),
    "STWWLT": ("stewarts_wilt", "score", _SAME), "ANTROT": ("anthracnose", "score", _SAME),
    "FUSERS": ("fusarium_ear_rot", "score", _SAME), "GIBERS": ("gibberella_ear_rot", "score", _SAME),
    "GIBROT": ("gibberella_stalk_rot", "score", _SAME), "DIPERS": ("diplodia", "score", _SAME),
    "GOSWLT": ("goss_wilt", "score", _SAME), "COMRST": ("common_rust", "score", _SAME),
    "SOURST": ("southern_rust", "score", _SAME), "EYESPT": ("eyespot", "score", _SAME),
    "HDSMT": ("head_smut", "% not infected", _SAME), "ECBLSI": ("ecb", "score", _SAME),
    # Read so that columns line up, but not carried into Cornpedia.
    **{c: ("", "", _SAME) for c in (
        "TSTWTN", "STKCNT", "STKCTE", "ESTCNT", "BRLPNE", "BRLPNL", "BRTPCN", "BORBMN", "CMSMT", "DIGENG", "EXTSTR",
        "HTFRM", "MILKLN", "ECB1LF", "ECB2SC", "MDMCPX", "CLN", "DRPEAR", "GRNAPP", "SDGVGR", "TASBLS", "DIPROT",
        "CRNLOD", "OILT", "PROT", "SHLPCT", "BARPLT", "TEXEAR", "KSZDCD", "LRTLSC", "ERTLSC", "STLPSC", "CORNLOD")},
}
BAYER = {
    "YLD": ("yield", "bu/ac", _SAME), "MST": ("moisture", "%", _SAME), "STLP": ("stalk_lodging", "%", _SAME),
    "RTLP": ("root_lodging", "%", _SAME), "SDV": ("seedling_vigor", "score", _FLIP),
    "PHT": ("plant_height", "cm", _INCH), "EHT": ("ear_height", "cm", _INCH), "TWT": ("test_weight", "lb/bu", _SAME),
    "STG": ("stay_green", "score", _FLIP), "GSPP": ("brittle_snap", "%", _SAME), "GDU": ("gdu_pollen", "GDU", _SAME),
    "SLK": ("gdu_silk", "GDU", _SAME), "DRP": ("dropped_ears", "%", _SAME),
    # Older tables head a column "MST PTS" and call it moisture, but its values (about 8 to 12) rise with yield, and
    # yield divided by them gives 19.6 on average, the usual percent moisture: it is yield per point of moisture.
    "MSTPTS": ("yield_per_moisture", "bu/ac per %", _SAME), "YM": ("yield_per_moisture", "bu/ac per %", _SAME),
    "FNSP": ("", "", _SAME), "SI": ("", "", _SAME),
}
# A head no trait is known for still takes up a column, so that its numbers do not land in the next one.
_OTHER_HEAD = re.compile(r"(?!HYBRID|VARIET|ENTR|COMPAR|TABLE|SIG|LEGEND|DEV)[A-Z][A-Z0-9_%]{1,7}")
# Lowest and highest value as Bayer prints it.
_PRINTED = {"YLD": (40, 330), "MST": (5, 45), "YM": (4, 20), "TWT": (45, 67), "PHT": (55, 150), "EHT": (15, 80), "SDV": (1, 9), "STG": (1, 9)}
_BAYER_NAMES = {"YLD_BE": "YLD", "YLD_B": "YLD", "YLD": "YLD", "MST": "MST", "STLP": "STLP", "STL%": "STLP", "STL": "STLP", "RTLP": "RTLP", "RTL": "RTLP", "RTILP": "RTLP", "RITLP": "RTLP", "RIL": "RTLP", "RIL%": "RTLP",
                "DRP": "DRP", "FLSTD": "FNSP",
                "RILP": "RTLP", "RTL%": "RTLP", "FNSP": "FNSP", "SDV": "SDV", "SV": "SDV", "PHT": "PHT", "EHT": "EHT",
                "TWT": "TWT", "TST": "TWT", "STG": "STG", "SG": "STG", "STGR": "STG", "TWIT": "TWT", "ELSTD": "FNSP", "NSP": "FNSP", "GSPP": "GSPP", "GDU": "GDU", "SLK": "SLK", "SI": "SI", "YM": "YM"}
MYCOGEN = (
    (r"^yield", "yield", "bu/ac"), (r"^moisture", "moisture", "%"), (r"^stalk lodg", "stalk_lodging", "%"),
    (r"^root lodg", "root_lodging", "%"), (r"^adjusted test", "test_weight", "lb/bu"),
    (r"^plant height", "plant_height", "cm"), (r"^.ar height", "ear_height", "cm"),
    (r"^biomass", "silage_yield", "tons/ac"), (r"^silage moist", "silage_moisture", "%"),
    (r"^starch", "silage_starch", "%"), (r"^crude prot", "silage_protein", "%"))
# Lowest and highest value believed, on the common scale.
RANGE = {"yield": (40, 330), "moisture": (9, 45), "test_weight": (45, 67), "plant_height": (150, 400),
         "ear_height": (40, 210), "gdu_pollen": (850, 1800), "gdu_silk": (850, 1800),
         # Some Mycogen patents print the silage rows one label off; these limits drop such a table's rows.
         "silage_yield": (10, 50), "silage_moisture": (50, 80), "silage_starch": (15, 50), "silage_protein": (4, 13)}


def common(code: str, how: str, value: float) -> float:
    """The printed value on the common scale."""
    if how == _TEN:
        value *= 10
    elif how == _LEFT:
        value = 100 - value
    elif how == _INCH:
        value *= 2.54
    elif how == _FLIP:
        value = 10 - value
    return round(value, 2)


_DIGITS = str.maketrans({"O": "0", "o": "0", "Q": "0", "l": "1", "I": "1", "i": "1", "S": "5", "|": "1", "B": "8", "T": "7", "Z": "2", "A": "4"})


def number(token: str) -> Optional[Tuple[float, bool]]:
    """Value of a printed number and whether its decimal point was seen."""
    token = token.strip("'\"‘’“”*;:_=~{}[]").rstrip(".,-—")
    token = re.sub(r"^[—–~-]+", "-", token)
    if not re.search(r"\d", token) and not re.fullmatch(r"[OlI][Ol1I]", token):
        return None
    token = token.translate(_DIGITS)
    if re.fullmatch(r"-?\d,\d{3}", token):
        return float(token.replace(",", "")), True
    token = token.replace(",", ".")
    if not re.fullmatch(r"-?(\d+(\.\d+)?|\.\d+)", token):
        return None
    return float(token), "." in token


def tenths(token: str) -> Optional[float]:
    """A number from a column that prints one decimal; a lost point is put back."""
    found = number(token)
    if found is None:
        return None
    value, pointed = found
    return value if pointed else value / 10


def middle(word: Word) -> float:
    return word[0] + word[1] / 2


def text_of(line: Iterable[Word]) -> str:
    return " ".join(str(w[4]) for w in line)


def _code(token: str, known: Iterable[str]) -> Optional[str]:
    token = re.sub(r"[^A-Z0-9%]", "", token.upper())
    if len(token) < 3:
        return None
    if token in known:
        return token
    found = get_close_matches(token, known, 1, 0.8) if len(token) >= 5 else []
    return found[0] if found else None


_SLOT = str.maketrans({"O": "0", "o": "0", "S": "5", "s": "5", "I": "1", "l": "1", "L": "1", "Z": "2"})


def hybrid_name(token: str) -> str:
    """A hybrid's printed name with the usual misreadings undone; suffixes stay."""
    token = re.sub(r"[^A-Za-z0-9/-]", "", token).strip("-/")
    token = re.sub(r"^XS(?=[A-Z0-9])", "X5", token)
    if re.fullmatch(r"[Xx]?[OQo0-9]{1,3}[A-Z][O0-9]{3}[A-Z]{0,3}", token) or re.match(r"[Xx][O0]", token):
        token = re.sub(r"(?<=\d)O|O(?=\d)|(?<=X)O", "0", token.replace("x", "X"))
        token = re.sub(r"(?<=\d)O|O(?=\d)", "0", token)
    elif re.match(r"[Pp][OoSsIlLZ0-9]{4}", token) and re.search(r"\d", token):
        token = "P" + token[1:5].translate(_SLOT) + token[5:]
    elif re.match(r"\d\d[A-Z][OS0-9lI]{2}", token):
        token = token[:3] + token[3:5].translate(_SLOT) + token[5:]
    elif re.match(r"DKC", token):
        head = re.match(r"DKC[S]?([O0-9SI]{2})-?([O0-9SI]{2})(.*)", token)
        if head:
            a, b = (g.replace("O", "0").replace("S", "5").replace("I", "1") for g in head.groups()[:2])
            token = f"DKC{a}-{b}{head.group(3)}"
    elif re.match(r"CH[O0-9]", token):
        token = "CH" + token[2:].replace("O", "0")
    return token


class Cell(str):
    """A printed number that remembers how sure the reading was."""
    sure = 0


def _place(words: Sequence[Word], columns: Sequence[Tuple[float, object]], reach: float) -> Dict[object, str]:
    """Each number to its nearest column; two numbers in one column void it."""
    cells: Dict[object, str] = {}
    twice = set()
    for word in words:
        if number(str(word[4])) is None:
            continue
        x = middle(word)
        at, key = min(columns, key=lambda c: abs(c[0] - x))
        if abs(at - x) <= reach:
            if key in cells:
                twice.add(key)
            cells[key] = Cell(word[4])
            cells[key].sure = word[3]
    return {k: v for k, v in cells.items() if k not in twice}


_BLUP = re.compile(r"BL[UO][PFR]")
_ERROR = re.compile(r"_*[S85s][EHFhe]_*$")


def blup_table(lines: Sequence[Sequence[Word]], own: str, rows: Optional[list] = None) -> List[Result]:
    """Pioneer predictions with standard errors. ``table`` is "part.row"; every row name goes to ``rows``."""
    out: List[Result] = []
    columns: List[Tuple[float, tuple]] = []
    header: List[Tuple[float, str]] = []
    reach, part_no, row_no = 0.0, 0, 0
    for line in lines:
        words = [w for w in line if str(w[4]).strip("_—-|")]
        found = []
        for w in words:
            for part in re.split(r"_+", str(w[4])):
                code = _code(part, PIONEER)
                if code:
                    found.append((middle(w), code))
        heads = [w for w in words if _BLUP.search(str(w[4])) or _ERROR.match(str(w[4]))]
        if len(heads) >= 2 and len(heads) >= len(words) - 3 and any(_BLUP.search(str(w[4])) for w in heads):
            pairs, k = [], 0
            while k < len(heads):
                if _BLUP.search(str(heads[k][4])):
                    right = heads[k + 1] if k + 1 < len(heads) and _ERROR.match(str(heads[k + 1][4])) else None
                    pairs.append((middle(heads[k]), middle(right) if right else None))
                k += 1
            columns = []
            gaps = [b - a for a, b in pairs if b]
            for at, right in pairs:
                centre = (at + right) / 2 if right else at
                near = min(header, key=lambda h: abs(h[0] - centre), default=None)
                if near and gaps and abs(near[0] - centre) < 0.9 * min(gaps) + 20:
                    columns += [(at, (near[1], "value"))] + ([(right, (near[1], "error"))] if right else [])
            names = [k[0] for _, k in columns if k[1] == "value"]
            if len(set(names)) != len(names):
                columns = []
            reach = 0.45 * min(gaps) if gaps else 0
            part_no, row_no, header = part_no + 1, 0, []
            continue
        if found and len(found) >= len(words) - 2:
            header, columns = found, []
            continue
        if not columns or not words:
            continue
        name = next((hybrid_name(str(w[4])) for w in words[:3] if re.search(r"\d", str(w[4])) and len(str(w[4]).strip("—-_.|")) >= 5
                     and re.search(r"[A-Z]", str(w[4]))), None)
        if not name:
            continue
        mine = same_hybrid(name, own)
        row_no += 1
        if rows is not None:
            rows.append((part_no, own if mine else name))
        cells = _place([w for w in words if w[0] > columns[0][0] - 1.2 * reach / 0.45], columns, reach)
        for code in {k[0] for k in cells if k[1] == "value"}:
            cell = cells[(code, "value")]
            value, error = tenths(cell), tenths(cells.get((code, "error"), ""))
            if value is not None:
                clear = re.fullmatch(r"\d+\.\d", cell) and cell.sure >= 88
                out.append(Result("blup", f"{part_no}.{row_no}", name, mine, code, value, error, None, "clear" if clear else ""))
    return out


def same_hybrid(a: str, own: str) -> bool:
    """Whether a printed name is the patented hybrid, allowing a letter read where it has a digit."""
    a, own = (re.sub(r"[^A-Za-z0-9]", "", s) for s in (a, own))
    if a.upper() == own.upper():
        return True
    return len(a) == len(own) and all(
        x.upper() == y.upper() or (y.isdigit() and x.isalpha()) or {x.upper(), y.upper()} <= set("I1L") for x, y in zip(a, own))


def settle(one: str, two: str, gap: str, low: float = 0, high: float = 2000) -> Optional[Tuple[float, float]]:
    """Two values and their printed difference, with lost decimal points put back where only one way fits."""
    ways = []
    for token in (one, two, gap):
        found = number(token or "")
        if found is None:
            return None
        value, pointed = found
        if not pointed and re.match(r"\W*0\d$", token or ""):  # "09" can only be 0.9
            value, pointed = value / 10, True
        ways.append([value] if pointed else [value, value / 10, value / 100])
    if low == 0 and all(len(w) == 3 for w in ways) and any(w[0] for w in ways):
        return None  # a percentage with no decimal point left anywhere could be ten times too high
    fits = {(a, b) for a in ways[0] for b in ways[1] for d in ways[2]
            if low <= a <= high and low <= b <= high and abs(abs(a - b) - abs(d)) <= 0.101}
    if len(fits) > 1:  # zero difference or tiny numbers: take the reading that needs least repair
        first = (ways[0][0], ways[1][0])
        return first if first in fits and all("." in t for t in (one, two)) else None
    return fits.pop() if fits else None


_STAT = {"mean1": "mean1", "meanl": "mean1", "mean": "mean1", "meani": "mean1", "mean2": "mean2", "locs": "locs",
         "loes": "locs", "loc": "locs", "reps": "reps", "diff": "diff", "prob": "prob"}


def paired_table(lines: Sequence[Sequence[Word]], own: str, other: str = "") -> Tuple[List[Result], str]:
    """A trait counts only when mean 1 less mean 2 gives the printed difference."""
    out: List[Result] = []
    columns, units, rows = [], {}, {}
    reach = 0.0

    def close() -> None:
        for at, (code, k) in columns:
            key = (code, k)
            get = lambda r: number(rows.get(r, {}).get(key, ""))  # noqa: E731
            one, two, diff = (tenths(rows.get(r, {}).get(key, "")) for r in ("mean1", "mean2", "diff"))
            if None in (one, two, diff) or units.get(key) == "%" or not other:
                continue
            if abs(abs(one - two) - abs(diff)) > 0.11:
                continue
            locs = get("locs")
            count = int(locs[0]) if locs and not locs[1] else None
            for name, value, mine in ((own, one, True), (other, two, False)):
                out.append(Result("paired", other, name, mine, code, value, None, count, "difference"))

    for line in lines:
        words = [w for w in line if str(w[4]).strip("_—-|")]
        said = text_of(words)
        found = re.search(r"(?i)variety ?# ?([12]):? *=? *(\S+)", said)
        if found:
            if rows:
                close()
            columns, rows = [], {}
            if found.group(1) == "2":
                other = hybrid_name(found.group(2))
            continue
        codes = [(middle(w), c) for w in words for c in [_code(str(w[4]), PIONEER)] if c]
        if codes and len(codes) >= 0.6 * len([w for w in words if len(str(w[4])) > 3]):
            if rows:
                close()
            columns = [(x, (c, k)) for k, (x, c) in enumerate(codes)]
            gaps = [b[0] - a[0] for a, b in zip(columns, columns[1:])]
            reach, rows, units = 0.5 * min(gaps) if gaps else 120, {}, {}
            continue
        if not columns or not words:
            continue
        label = next((_STAT.get(re.sub(r"[^a-z0-9]", "", str(w[4]).lower())) for w in words[:3]
                      if re.sub(r"[^a-z0-9]", "", str(w[4]).lower()) in _STAT), None)
        if re.search(r"ABS|MN", said) and not label:
            for w in words:
                at, key = min(columns, key=lambda c: abs(c[0] - middle(w)))
                if str(w[4]) in ("MN", "%", "%MN"):
                    units[key] = "%"
        elif label and label not in rows:
            first = min(c[0] for c in columns) - reach
            rows[label] = _place([w for w in words if middle(w) >= first], columns, reach)
    if rows:
        close()
    return out, other


def selected_table(lines: Sequence[Sequence[Word]], own: str, rows: Optional[list] = None) -> List[Result]:
    """Bayer: a trait counts only when the printed deviation is the difference."""
    out: List[Result] = []
    columns, reach, every, headed = [], 0.0, False, False

    def cells(words: Sequence[Word]) -> Dict[object, str]:
        numbers = [w for w in words if number(str(w[4])) is not None]
        if every and len(numbers) == len(columns):  # a full row goes in order, however it was spaced
            return {code: Cell(w[4]) for (_, code), w in zip(columns, numbers)}
        return _place(words, columns, reach)

    rows = [] if rows is None else rows  # carried over when a comparison runs on to the next page
    points = any(re.search(r"\bPTS\b", text_of(line)) for line in lines)
    for line in lines:
        words = [w for w in line if str(w[4]).strip("_—-|=")]
        codes = []
        for w in words:
            token = re.sub(r"[^A-Z%_]", "", str(w[4]).upper()).strip("_")
            if token in _BAYER_NAMES and str(w[4]).upper() == str(w[4]):
                codes.append((middle(w), _BAYER_NAMES[token]))
            elif _OTHER_HEAD.fullmatch(str(w[4])) and not re.search(r"\d{2}", str(w[4])):
                codes.append((middle(w), f"?{len(codes)}"))
        known = [c for _, c in codes if c[0] != "?"]
        if columns and headed and codes and len(codes) == sum(bool(re.search(r"[A-Z%]", str(w[4]))) for w in words[1:]) \
                and not any(number(str(w[4])) for w in words):
            # Heads on two lines: a trait on the second one stands between those of the first.
            for x, code in codes:
                if code[0] != "?" and code not in {c for _, c in columns} \
                        and all(abs(x - at) > 0.5 * reach for at, _ in columns):
                    columns = sorted(columns + [(x, code)])
            gaps = [b[0] - a[0] for a, b in zip(columns, columns[1:])]
            reach, every, headed = 0.5 * min(gaps), False, False
            continue
        headed = False
        if len(known) >= 4:
            headed = True
            whole = [str(w[4]) for w in words if re.search(r"[A-Z]{2}", str(w[4]))]
            every = len(whole) == len(codes)
            if len({c for _, c in codes}) == len(codes):
                columns = codes
                gaps = [b[0] - a[0] for a, b in zip(codes, codes[1:])]
                reach = 0.5 * min(gaps)
            continue
        if not columns or not words:
            continue
        label = str(words[0][4])
        if re.match(r"(?i)dev|diff", label):
            dev = cells(words[1:])
            if len(rows) >= 2:
                (a, first), (b, second) = rows[-2:]
                if same_hybrid(b, own):
                    (a, first), (b, second) = (b, second), (a, first)
                proven = {}
                for _, code in columns:
                    if code[0] == "?" or not BAYER[code][0]:
                        continue
                    if code in ("GDU", "SLK"):
                        x, y, d = (number(r.get(code, "")) for r in (first, second, dev))
                        if x and y and d and abs(abs(x[0] - y[0]) - abs(d[0])) <= 1.01:
                            proven[code] = x[0], y[0]
                        continue
                    pair = settle(first.get(code), second.get(code), dev.get(code), *_PRINTED.get(code, (0, 110)))
                    if pair:
                        proven[code] = pair
                # A patent that prints a column twice moves every later one: moisture shows it.
                shifted = any((number(r.get("MST") or "") or (15,))[0] > 100 and "." in r["MST"] for r in (first, second))
                if points and "MST" in proven and max(proven["MST"]) < 13:
                    proven["MSTPTS"] = proven.pop("MST")
                for code, pair in ({} if shifted else proven).items():
                    for name, value, mine in ((own, pair[0], True), (b, pair[1], False)):
                        out.append(Result("selected", b, name, mine, code, value, None, None, "difference"))
            rows.clear()
        elif re.search(r"\d", text_of(words[:2])) and not re.match(r"(?i)sig", label):
            k = 2 if re.match(r"(?i)dkc?$", label) else 1
            name = hybrid_name("".join(str(w[4]) for w in words[:k]))
            if len(name) >= 4:
                rows.append((name, cells(words[k:])))
    return out


def column_table(lines: Sequence[Sequence[Word]], own: str) -> List[Result]:
    """Mycogen: one hybrid to a column, named above 'Characteristic'."""
    names: List[Tuple[float, str]] = []
    out: List[Result] = []
    for line in lines:
        words = [w for w in line if str(w[4]).strip("_—-|")]
        said = text_of(words)
        if re.match(r"(?i)\W*(?:\d+ )?characteristic", said):
            names = []
            for w in words[1:]:
                token = hybrid_name(str(w[4]))
                if re.search(r"\d", token) and len(token) >= 4:
                    names.append((middle(w), token))
            continue
        if len(names) < 2:
            continue
        label = re.sub(r"^[^A-Za-z]+", "", said)
        for pattern, code, _unit in MYCOGEN:
            if re.search(pattern, label, re.I):
                gaps = [b[0] - a[0] for a, b in zip(names, names[1:])]
                cells = _place(words[1:], [(x, k) for k, (x, _) in enumerate(names)], 0.5 * min(gaps))
                for k, cell in cells.items():
                    value = number(cell)
                    low, high = RANGE.get(code, (1, 0))
                    # Yield, heights and the like are printed whole; a tenth of the number would be out of range.
                    if value and (value[1] or low <= value[0] <= high and value[0] / 10 < low):
                        first = k == 0
                        clear = "clear" if cell.sure >= 88 else ""
                        out.append(Result("columns", "", own if first else names[k][1], first, code, value[0], None, None, clear))
    return out


_STACKED = (("BU ACR", "YIELD"), ("TST WT", "TSTWT"), ("MST", "MST"), ("PLT HT", "PLTHT"), ("EAR HT", "EARHT"),
            ("GDU SHD", "GDUSHD"), ("GDU SLK", "GDUSLK"), ("STA GRN", "STAGRN"), ("SDG VGR", "EGRWTH"), ("GLF SPT", "GLFSPT"),
            ("NLF BLT", "NLFBLT"), ("SLF BLT", "SLFBLT"), ("GOS WLT", "GOSWLT"), ("STW WLT", "STWWLT"), ("ANT ROT", "ANTROT"),
            ("FUS ERS", "FUSERS"), ("GIB ERS", "GIBERS"), ("DIP ERS", "DIPERS"), ("EYE SPT", "EYESPT"), ("COM RST", "COMRST"),
            ("SOU RST", "SOURST"), ("HD SMT", "HDSMT"))


def report_table(lines: Sequence[Sequence[Word]], own: str, other: str = "") -> Tuple[List[Result], str]:
    """Pioneer before about 2007: headings stacked over a column, then TOTAL SUM 1 and 2, LOCS, REPS, DIFF."""
    out: List[Result] = []
    heads: List[Tuple[float, str]] = []
    rows: Dict[str, List[Word]] = {}
    for line in lines:
        words = [w for w in line if str(w[4]).strip("_—-|=")]
        said = text_of(words).upper()
        found = re.search(r"VARIETY ?# ?([12])\W*(\S+)", said)
        if found:
            heads, rows = [], {}
            if found.group(1) == "2":
                other = hybrid_name(found.group(2))
            continue
        if re.search(r"TOTAL|\bSUM\b", said) and re.search(r"\d", said):
            at = next((k for k, w in enumerate(words) if re.search(r"SUM", str(w[4]).upper())), 0)
            rows = {"1": words[at + 2:]}
        elif "1" in rows and "2" not in rows and re.match(r"\W*2\b", said):
            rows["2"] = words[1:]
        elif rows and re.match(r"\W*(LOC|LOE)", said):
            rows["LOCS"] = words[1:]
        elif rows and re.match(r"\W*DIFF", said):
            columns = _stack(heads)
            if columns and other:
                gaps = [b[0] - a[0] for a, b in zip(columns, columns[1:])]
                reach = 0.5 * min(gaps) if gaps else 80
                cells = {k: _place(v, columns, reach) for k, v in {**rows, "DIFF": words[1:]}.items()}
                for _, key in columns:
                    if not key[0]:
                        continue
                    low, high = _OLD.get(key[0], (1, 9))
                    pair = settle(*(cells.get(k, {}).get(key, "") for k in ("1", "2", "DIFF")), low, high)
                    if not pair:
                        continue
                    count = number(cells.get("LOCS", {}).get(key, ""))
                    for name, value, mine in ((own, pair[0], True), (other, pair[1], False)):
                        out.append(Result("report", other, name, mine, key[0], value, None,
                                          int(count[0]) if count and not count[1] else None, "difference"))
            heads, rows = [], {}
        elif not rows:
            if len(words) > 1 and not re.search(r"\d{2}", said) or re.search(r"ABS|MN\b", said):
                heads += [(middle(w), re.sub(r"[^A-Z%]", "", str(w[4]).upper())) for w in words]
        elif re.search(r"PR ?>", said):
            heads, rows = [], {}
    return out, other


_OLD = {"YIELD": (40, 330), "MST": (9, 45), "TSTWT": (45, 67), "PLTHT": (55, 400), "EARHT": (15, 210),
        "GDUSHD": (85, 180), "GDUSLK": (85, 180), "HDSMT": (0, 100)}


def _stack(heads: List[Tuple[float, str]]) -> List[Tuple[float, tuple]]:
    """Columns from headings printed one above the other; only absolute columns get a trait."""
    groups: List[List[Tuple[float, str]]] = []
    for x, word in sorted((h for h in heads if h[1]), key=lambda h: h[0]):
        if groups and x - groups[-1][-1][0] < 48:
            groups[-1].append((x, word))
        else:
            groups.append([(x, word)])
    columns = []
    for k, group in enumerate(groups):
        # Words come back in reading order, top to bottom.
        inside = [w for h in heads for w in [h[1]] if group[0][0] <= h[0] <= group[-1][0]]
        said = " ".join(inside)
        code = next((c for label, c in _STACKED if label in said), "") if "ABS" in said else ""
        columns.append((sum(g[0] for g in group) / len(group), (code, k)))
    return columns


def _sides(pages: Dict[str, Dict[str, list]]) -> Dict[str, List[Tuple[str, list]]]:
    """Reading order of the page: halves, the whole page, and the whole page cut in two."""
    order = sorted({p for side in pages.values() if isinstance(side, dict) for p in side}, key=int)
    halves, whole, cut = [], [], []
    for page in order:
        for side in "LR":
            if page in pages.get(side, {}):
                halves.append((page + side, pages[side][page]))
        lines = pages.get("W", {}).get(page)
        if lines:
            whole.append((page + "W", lines))
            width = 2560
            for side, inside in (("L", lambda x: x < width * 0.51), ("R", lambda x: x > width * 0.49)):
                part = [[w for w in line if inside(middle(w))] for line in lines]
                cut.append((page + side, [line for line in part if line]))
    return {"halves": halves, "whole": whole, "cut": cut}


def _blocks(sequences: Dict[tuple, List[str]], own: str) -> Dict[tuple, str]:
    """The comparison each row belongs to: the patented hybrid opens one, the hybrids under it share it.

    The same rows repeat under every set of traits, so a part where a row was missed is lined up with
    the order most parts agree on.
    """
    orders = Counter(tuple(names) for names in sequences.values() if own in names)
    full: List[tuple] = []
    for order, count in sorted(orders.items(), key=lambda o: (-o[1] * len(o[0]), o[0])):
        close = any(SequenceMatcher(None, order, f, False).ratio() > 0.6 for f in full)
        if not close and (count > 1 or not full):
            full.append(order)
    where: Dict[tuple, str] = {}
    for key, names in sequences.items():
        best = max(range(len(full)), key=lambda k: SequenceMatcher(None, names, full[k], False).ratio(), default=None)
        if best is None:
            continue
        order, at = full[best], {}
        if len(order) == len(names):
            at = {i: i for i in range(len(names)) if names[i] == order[i]}
        else:
            for a, b, size in SequenceMatcher(None, names, order, False).get_matching_blocks():
                at.update({a + k: b + k for k in range(size)})
            for i, name in enumerate(names):  # a hybrid's two rows look alike when one is missing
                if name == own and i + 1 < len(names) and i + 1 in at and at[i + 1] and order[at[i + 1] - 1] == own:
                    at[i] = at[i + 1] - 1
        for i, j in at.items():
            group = order[:j + 1].count(own)
            if group:
                where[key + (i + 1,)] = f"{best + 1}.{group}"
    return where


def read_patent(pages: Dict[str, Dict[str, list]], own: str) -> Dict[str, List[Result]]:
    """Every table row as read from the half pages, the whole page, and the whole page cut in two."""
    found: Dict[str, List[Result]] = {}
    sequences: Dict[tuple, List[str]] = {}
    for way, sheets in _sides(pages).items():
        rows: List[Result] = []
        other = old = ""
        pending: list = []
        for sheet, lines in sheets:
            said = "\n".join(text_of(x) for x in lines)
            if "BLUP" in said:
                names: List[Tuple[int, str]] = []
                rows += [r._replace(table=f"{way}/{sheet}/{r.table}") for r in blup_table(lines, own, names)]
                for part, name in names:
                    sequences.setdefault((way, sheet, part), []).append(name)
            if re.search(r"(?i)variety ?# ?[12]|hybrid comparison", said) or other and re.search(r"(?m)^.{0,8}Mean", said):
                more, other = paired_table(lines, own, other)
                rows += more
            if re.search(r"TOTAL ?SUM|SUM ?1", said):
                more, old = report_table(lines, own, old)
                rows += more
            if re.search(r"(?i)selected hybrid|YLD", said):
                rows += selected_table(lines, own, pending)
            if re.search(r"(?i)characteristic", said) and re.search(r"(?i)yield \(bu/|biomass \(", said):
                rows += column_table(lines, own)
        found[way] = rows
    where = _blocks(sequences, own)
    for way, rows in found.items():
        placed = []
        for r in rows:
            if r.layout == "blup":
                _, sheet, spot = r.table.split("/")
                part, row = map(int, spot.split("."))
                block = where.get((way, sheet, part, row))
                if block is None:
                    continue
                r = r._replace(table=block)
            placed.append(r)
        found[way] = placed
    return found


class Trial(NamedTuple):
    """One hybrid's result for one trait in one comparison."""
    layout: str
    block: str
    entry: str
    own: bool
    trait: str
    value: float
    unit: str
    error: Optional[float]
    locations: Optional[int]
    printed: str
    printed_code: str


def _slip(read: str, true: str) -> bool:
    """Whether one misread, lost or doubled character turns one name into the other."""
    if len(read) == len(true):
        off = [{a.upper(), b.upper()} for a, b in zip(read, true) if a != b]
        return 0 < len(off) <= 2 and all(o in _ALIKE for o in off)
    short, long = sorted((read, true), key=len)
    return len(long) - len(short) == 1 and len(short) >= 4 and any(long[:k] + long[k + 1:] == short for k in range(len(long)))


def _snap(names: Dict[str, int], own: str) -> Dict[str, str]:
    """Rare spellings of a check to the spelling the patent's pages mostly show."""
    out = {}
    for name in names:
        better = [n for n in names if names[n] >= (3 if len(n) == len(name) else 1.5) * names[name] and _slip(name, n)]
        out[name] = own if _slip(name, own) else max(better, key=names.get) if better else name
    return out


_ALIKE = [set(p) for p in ("0O", "0A", "0N", "0U", "1I", "1L", "5S", "8B", "8S", "2Z", "4U", "4A", "6G", "7T", "0Q", "0D", "3S", "6S")]


def agreed(readings: Dict[str, List[Result]], own: str) -> List[Trial]:
    """Results that two readings share, that the table's arithmetic proves, or that were read clearly.

    A cell read clearly but contradicted by another clear reading is dropped.
    """
    counts: Dict[str, int] = {}
    for rows in readings.values():
        for r in rows:
            if not r.own:
                counts[r.entry] = counts.get(r.entry, 0) + 1
    names = _snap(counts, own)
    spots: Dict[tuple, Dict[str, set]] = {}
    for way, rows in readings.items():
        for r in rows:
            page = r.table if r.layout == "blup" else ""
            spots.setdefault((r.layout, page, names.get(r.entry, own) if not r.own else own, r.code), {}).setdefault(
                "halves" if way == "halves" else "page", set()).add(r.printed)
    kept: Dict[tuple, Result] = {}
    clash = set()
    for way in ("halves", "cut", "whole"):
        for r in readings.get(way, []):
            name = own if r.own else names[r.entry]
            page = r.table if r.layout == "blup" else ""
            seen = spots[(r.layout, page, name, r.code)]
            twice = r.printed in seen.get("halves", ()) and r.printed in seen.get("page", ())
            if not (r.proof or twice):
                continue
            key = (r.layout, r.table if r.own or r.layout == "blup" else name, name, r.code)
            if key in kept and kept[key].printed != r.printed:
                # Bayer and paired tables may repeat a comparison; the first one stands.
                if r.layout == "blup" and not twice:
                    clash.add(key)
                continue
            kept.setdefault(key, r._replace(entry=name))
    out = []
    tall: Dict[str, float] = {}
    for r in kept.values():
        if r.code == "PLTHT":
            tall[r.table] = max(r.printed, tall.get(r.table, 0))
    for key, r in kept.items():
        if key in clash:
            continue
        if r.layout == "columns":
            trait, unit, how = r.code, next(u for _, c, u in MYCOGEN if c == r.code), _SAME
        else:
            trait, unit, how = (BAYER if r.layout == "selected" else PIONEER)[r.code]
        if not trait:
            continue
        if trait in ("plant_height", "ear_height") and r.layout != "selected" and r.layout != "columns":
            if r.layout == "blup" or tall.get(r.table, 300) < 150:
                how = _INCH
        value = common(r.code, how, r.printed)
        low, high = RANGE.get(trait, (1, 9) if unit == "score" else (0, 100) if unit.startswith("%") else (0, 1e4))
        if not low <= value <= high:
            continue
        error = round(r.error * (2.54 if how == _INCH else 10 if how == _TEN else 1), 2) if r.error is not None else None
        out.append(Trial(r.layout, r.table, r.entry, r.own, trait, value, unit, error, r.locations, "%g" % r.printed, r.code))
    return out
