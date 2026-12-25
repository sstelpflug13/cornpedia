"""Hybrids of a patented inbred line in the trial tables of the line's own patent.

KWS and Limagrain print yield, moisture and their ratio, so a row proves
itself. Bayer prints a named hybrid of the line against named hybrids, with the
deviation. Checks called only "Control Hybrid 1" are kept under that name: the
same words in another patent do not mean the same hybrid.
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import get_close_matches
from typing import Dict, List, NamedTuple, Optional, Sequence

from cornpedia.ingest.hybrid_tables import (BAYER, MYCOGEN, RANGE, column_table, common, hybrid_name, number,
                                            selected_table, settle)
from cornpedia.ingest.patent_tables import hybrid_trials


class Row(NamedTuple):
    trial: str
    entry: str
    own: bool       # a hybrid of the patented line
    named: bool     # the hybrid can be recognised outside this patent
    trait: str
    value: float
    unit: str
    reps: int


def placed(text: str) -> List[list]:
    """Words of a plain page with the column they start in, as the table readers expect."""
    return [[[m.start() * 10, len(m.group()) * 10, 0, 96, m.group()] for m in re.finditer(r"\S+", line)]
            for line in text.split("\n") if line.strip()]


def laid_out(lines: Sequence[Sequence[list]]) -> str:
    """Words with their places on the page as text in which the columns still stand apart."""
    out = []
    for words in lines:
        text, end = "", None
        for x, width, *_, token in sorted(words):
            letter = max(8.0, width / max(1, len(str(token))))
            gap = 0 if end is None else x - end
            text += " " * (0 if end is None else 1 if gap < 1.6 * letter else round(gap / 14)) + str(token)
            end = x + width
        out.append(" " * round(min((w[0] for w in words), default=0) / 14) + text)
    return "\n".join(out)


def _label(printed: str, line: str) -> tuple:
    printed = printed.strip()
    if re.search(r"(?i)hyb", printed):
        digit = re.search(r"(\d{1,2})\W*$", printed)
        own = bool(re.search(r"xper|perim|mental|\bt?al Hyb", printed))
        return ("Experimental hybrid " if own else "Control hybrid ") + (digit.group(1) if digit else "?"), own, False
    # A line number from the margin can stick to the name.
    name = hybrid_name(re.sub(r"^\d{1,2}(?=(?:DKC|P[O0-9]{4}))", "", printed))
    return name, line.upper() in printed.upper(), True


def ratio_trials(readings: Sequence[str], line: str) -> List[Row]:
    votes: Dict[tuple, Counter] = {}
    for text in readings:
        for trial in hybrid_trials(text):
            if not trial["year"] or not trial["reps"]:
                continue
            for printed, grain, water, weight in trial["rows"]:
                entry, own, named = _label(printed, line)
                key = trial["year"], trial["reps"], grain, water
                votes.setdefault(key, Counter())[(entry, own, named, weight)] += 1
    rows = []
    for (year, reps, grain, water), seen in votes.items():
        (entry, own, named, _), _count = seen.most_common(1)[0]
        if entry.endswith("?") or len(entry) < 4:
            continue
        weights = Counter()
        for (_, _, _, weight), n in seen.items():
            weights[weight] += n
        trial = f"{year}, {reps} reps"
        rows += [Row(trial, entry, own, named, "yield", grain, "bu/ac", reps),
                 Row(trial, entry, own, named, "moisture", water, "%", reps)]
        weight, n = weights.most_common(1)[0]
        if n >= 2:
            rows.append(Row(trial, entry, own, named, "test_weight", weight, "lb/bu", reps))
    return rows


def deviation_trials(readings: Sequence[str]) -> List[Row]:
    found = {}
    for text in readings:
        own = re.search(r"Comparative Data for ([A-Z]{2}\s?[O0-9]{4,8}|\S*\d\S*?),? a Hybrid", text) \
            or re.search(r"Comparative Data for (CH[O0-9]+)", text)
        if not own:
            continue
        for r in selected_table(placed(text), hybrid_name(own.group(1))):
            trait, unit, how = BAYER[r.code]
            found.setdefault((r.table, r.entry, trait), Row(
                "beside " + r.table, r.entry, r.own, True, trait, common(r.code, how, r.printed), unit, 0))
    return list(found.values())


# Syngenta's column heads: trait, unit, how to reach the common scale. Its vigour and emergence ratings have 1 as best.
SYNGENTA = {
    "YIELD": ("yield", "bu/ac", "same"), "MOIST": ("moisture", "%", "same"), "TWT": ("test_weight", "lb/bu", "same"),
    "PCTERL": ("early_root_lodging", "%", "same"), "PLTLRL": ("root_lodging", "%", "same"),
    "PCTSL": ("stalk_lodging", "%", "same"), "PCTPUSH": ("push_test", "%", "same"), "PCTDE": ("dropped_ears", "%", "same"),
    "PCTGS": ("brittle_snap", "%", "same"), "PCTBARREN": ("barren_plants", "%", "same"),
    "PCTSG": ("stay_green_percent", "%", "same"), "EMERGE": ("emergence", "score", "10 minus"),
    "VIGOR": ("seedling_vigor", "score", "10 minus"), "HUSS50": ("gdu_silk", "GDU", "same"),
    "HUPS50": ("gdu_pollen", "GDU", "same"), "PLTHT": ("plant_height", "cm", "same"),
    "EARHT": ("ear_height", "cm", "same"), "STAND": ("", "", "same"),
}
_BELIEVED = {**RANGE, "score": (1, 9), "%": (0, 100), "gdu_silk": (850, 1800), "gdu_pollen": (850, 1800)}


def _head(token: str) -> str:
    """A Syngenta column head as printed, from its reading."""
    token = re.sub(r"[^A-Z0-9]", "", token.upper()).replace("0O", "0").replace("O0", "0")
    if re.match(r"HU[SP]", token):
        return "HUSS50" if token.startswith("HUS") else "HUPS50"
    if token in SYNGENTA:
        return token
    near = get_close_matches(token, SYNGENTA, 1, 0.75) if len(token) >= 4 else []
    return near[0] if near else ""


def _row(line: str, columns: List[tuple]) -> Dict[str, str]:
    """The numbers of a row under their heads; a full row is taken in order."""
    # A stray quote or bracket belongs to the page, not the number.
    found = [(m.start() + len(m.group()) / 2, m.group()) for m in re.finditer(r"\S+", line)
             if number(m.group()) is not None]
    if len(found) == len(columns):
        return {code: token for (_, code), (_, token) in zip(columns, found)}
    if not found or len(columns) < 2:
        return {}
    reach = 0.5 * min(b[0] - a[0] for a, b in zip(columns, columns[1:]))
    cells: Dict[str, str] = {}
    for x, token in found:
        at, code = min(columns, key=lambda c: abs(c[0] - x))
        if abs(at - x) <= reach and code not in cells:
            cells[code] = token
    return cells


def paired_hybrids(readings: Sequence[str], line: str) -> List[Row]:
    """Syngenta: 'Paired Hybrid Comparison' tables. A value counts when the printed difference proves it."""
    votes: Dict[tuple, Counter] = {}
    for text in readings:
        columns: List[tuple] = []
        rows: List[tuple] = []
        locations: Dict[str, str] = {}
        other = ""
        for raw in text.split("\n"):
            said = raw.strip(" '\"‘’*_|")
            head = re.match(r"\W*Hybrid\s+(?=[A-Z])", raw)
            if head:
                heads = [(m.start() + len(m.group()) / 2, _head(m.group())) for m in re.finditer(r"\S+", raw[head.end():])]
                columns = [(x + head.end(), c) for x, c in heads if c]
                rows, locations = [], {}
                if len(columns) < 2 or len(columns) != len(heads) or len({c for _, c in columns}) != len(columns):
                    columns = []
                continue
            # Since 2026 the table stands the other way: one trait to a row.
            if re.search(r"(?i)#\s?Exp\S*\s+Diff", raw):
                other = (re.findall(r"Hybr[il1]d\s?(\d)(?!\S*\s*w)", raw) or [""])[-1]
                columns = []
                continue
            if other and not columns:
                first = re.match(r"\W*(?:\d{1,2}\s+)?([A-Za-z]\S+)\s+(.*)", raw)
                code = _head(first.group(1)) if first else ""
                cells = [t for t in first.group(2).replace("©", "").replace("=", " ").split() if number(t)] if code else []
                if len(cells) >= 4 and SYNGENTA[code][0]:
                    trait, unit, how = SYNGENTA[code]
                    pair = settle(cells[0], cells[1], cells[3], *_BELIEVED.get(trait, _BELIEVED.get(unit, (0, 2000))))
                    count = number(cells[2])
                    if pair and count[0] == int(count[0]):
                        key = other, trait, common(code, how, pair[0]), common(code, how, pair[1])
                        votes.setdefault(key, Counter())[int(count[0])] += 1
                continue
            if not columns:
                continue
            name = re.match(r"\W*(Hybr[il1]d\s?[\dlI]{1,2})\b", raw)
            if name:
                number_ = re.sub(r"\D", "", re.sub(r"[lI]$", "1", name.group(1)))
                rows.append((number_, _row(" " * name.end() + raw[name.end():], columns)))
            elif re.match(r"(?i)#\s?Exp", said) and rows:
                locations = _row(re.sub(r"^\W*#\s?Expts?\W?", lambda m: " " * len(m.group()), raw), columns)
            elif re.match(r"(?i)diff", said):
                gap = _row(re.sub(r"^\W*Diff", lambda m: " " * len(m.group()), raw), columns)
                if len(rows) == 2 and rows[0][0] != rows[1][0]:
                    for _, code in columns:
                        trait, unit, how = SYNGENTA[code]
                        if not trait:
                            continue
                        low, high = _BELIEVED.get(trait, _BELIEVED.get(unit, (0, 2000)))
                        pair = settle(rows[0][1].get(code), rows[1][1].get(code), gap.get(code), low, high)
                        if pair:
                            count = number(locations.get(code, ""))
                            key = rows[1][0], trait, common(code, how, pair[0]), common(code, how, pair[1])
                            votes.setdefault(key, Counter())[int(count[0]) if count and count[0] == int(count[0]) else 0] += 1
                rows = []
    best: Dict[tuple, tuple] = {}
    for (other, trait, one, two), seen in votes.items():
        n = sum(seen.values())
        if (other, trait) not in best or n > best[(other, trait)][0]:
            best[(other, trait)] = n, one, two, seen.most_common(1)[0][0]
    out = []
    units = {trait: unit for trait, unit, _ in SYNGENTA.values()}
    for (other, trait), (_, one, two, count) in best.items():
        trial = "beside Control hybrid " + other
        out += [Row(trial, "Experimental hybrid 1", True, False, trait, one, units[trait], count),
                Row(trial, "Control hybrid " + other, False, False, trait, two, units[trait], count)]
    return out


def commercial_columns(readings: Sequence[str], line: str) -> List[Row]:
    """Mycogen: 'Hybrid From X Compared With Other Commercial Hybrids', one hybrid to a column.

    Nothing in the table proves a number, so two readings of the page must agree.
    """
    votes: Dict[tuple, Counter] = {}
    for text in readings:
        if not re.search(r"(?i)commercial\s+hybrids|hybrid from", text):
            continue
        for r in column_table(placed(text), line):
            votes.setdefault((r.entry, r.own, r.code), Counter())[r.printed] += 1
    units = {trait: unit for _, trait, unit in MYCOGEN}
    out = []
    for (entry, own, trait), seen in votes.items():
        ranked = seen.most_common(2)
        if ranked[0][1] < 2 or len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
            continue
        low, high = _BELIEVED.get(trait, _BELIEVED.get(units[trait], (0, 2000)))
        if low <= ranked[0][0] <= high:
            out.append(Row("beside named hybrids", entry, own, not own, trait, ranked[0][0], units[trait], 0))
    return out


def _numbers(tokens: Sequence[str]) -> List[Optional[float]]:
    out = []
    for token in tokens:
        value = number(token.strip("|«=~()"))
        out.append(value[0] if value else None)
    return out


def plain_rows(readings: Sequence[str], line: str) -> List[Row]:
    """Beck's, L & P and other small breeders: one hybrid to a row, yield then moisture, then test weight.

    Yield and moisture must be read the same twice, or be proved by a printed yield to moisture ratio.
    Lodging and heights stand in different places from table to table and are left out.
    """
    votes: Dict[tuple, Counter] = {}
    weights: Dict[tuple, Counter] = {}
    proved = set()
    for text in readings:
        table, lines = "", [raw.strip() for raw in text.split("\n")]
        for i, raw in enumerate(lines):
            title = re.search(r"\bTABLE\s?(\d{1,2}[A-Z]?)\b", raw)
            if title:
                table = "Table " + title.group(1)
                continue
            if not table:
                continue
            tokens = [t for t in re.sub(r"[«=~|]|—(?=\d)", " ", raw).split() if re.search(r"\w", t)]
            values = _numbers(tokens)
            for k in range(1, len(tokens) - 1):
                grain = values[k]
                if grain is None or not 80 <= grain <= 320 or k > 9:
                    continue
                ratio = values[k + 2] is not None and values[k + 1] and abs(grain / values[k + 1] - values[k + 2]) <= 0.11 \
                    if k + 2 < len(tokens) else False
                if k + 2 < len(tokens) and values[k + 1] and re.fullmatch(r"\d{3}", tokens[k + 2]) \
                        and abs(grain / values[k + 1] - int(tokens[k + 2]) / 10) <= 1:
                    values[k + 2] = int(tokens[k + 2]) / 10  # ratio first, moisture with its point lost
                    tokens[k + 2] = str(values[k + 2])
                early = k + 2 < len(tokens) and values[k + 1] and values[k + 2] and values[k + 1] < values[k + 2] \
                    and abs(grain / values[k + 2] - values[k + 1]) <= 0.5  # averages of ratios
                water = values[k + 2] if early else values[k + 1]
                if water is None or not 12 <= water <= 35 or "." not in tokens[k + 2 if early else k + 1].replace(",", "."):
                    continue
                name = " ".join(t for t in tokens[:k] if not re.fullmatch(r"20[012]\d(?:-20[012]\d)?|\d{1,3}", t.strip(".,")))
                if not re.search(r"\d", name) and not re.match(r"Experi|Control", name) or len(name) > 45 or "column" in name:
                    break
                own = re.sub(r"\W", "", hybrid_name(line)).upper() in re.sub(r"\W", "", name).upper().replace("O", "0") \
                    or re.sub(r"\W", "", line).upper() in re.sub(r"\W", "", name).upper().replace("S8", "S")
                if re.match(r"Experi|Control", name):
                    digit = next((m.group(1) for later in lines[i + 1:i + 4]
                                  if (m := re.search(r"Hybrid (\d+)", later))), "?")
                    own, name = name.startswith("Exp"), ("Experimental hybrid " if name.startswith("Exp") else "Control hybrid ") + digit
                elif own:
                    name = "Hybrid of " + line
                else:
                    name = hybrid_name(re.sub(r"\s+", " ", name))
                key = table, grain, water
                votes.setdefault(key, Counter())[(name, own)] += 1
                if ratio or early:
                    proved.add(key)
                heavy = next((v for v in values[k + 2:k + 7] if v and 48 <= v <= 64.5), None)
                if heavy:
                    weights.setdefault(key, Counter())[heavy] += 1
                break
    out = []
    if len(proved) * 2 > len(votes):  # the table prints the ratio, so a row without it was misread
        votes = {key: seen for key, seen in votes.items() if key in proved}
    for key, seen in votes.items():
        (name, own), n = seen.most_common(1)[0]
        if sum(seen.values()) < 2 or n < 2 and key not in proved or name.endswith("?") or len(name) < 4:
            continue
        table, grain, water = key
        named = not re.match(r"Experimental|Control|Hybrid of", name)
        out += [Row(table, name, own, named, "yield", grain, "bu/ac", 0),
                Row(table, name, own, named, "moisture", water, "%", 0)]
        heavy = weights.get(key, Counter()).most_common(1)
        if heavy and heavy[0][1] >= 2:
            out.append(Row(table, name, own, named, "test_weight", heavy[0][0], "lb/bu", 0))
    return out if any(r.own for r in out) else []


_CROSS = re.compile(r"\W*([A-Z][A-Z0-9]{2,}(?:-\d+)?)\s*[xX]\s*([A-Z]{1,3}[0-9][A-Z0-9]*|\d{2,4}[A-Z]*)?(?=[\s.,\W])")


def _spread(token: str, signed: bool) -> List[float]:
    """What a printed number may have been: as read, or with a lost point put back."""
    token = token.strip("|«=~()“”\"'’:").replace("—", "-").rstrip(".,:)")
    whole = re.fullmatch(r"([+-]?)(\d{1,4}(?:[.,]\d{1,2})?)", token)
    if not whole or signed is False and whole.group(1):
        return []
    size = float(whole.group(2).replace(",", "."))
    sizes = [size] if re.search(r"[.,]", token) else [size, size / 10, size / 100]
    return [-v for v in sizes] if whole.group(1) == "-" else sizes


def _fits(tokens: Sequence[str], own: Optional[tuple]) -> Optional[tuple]:
    """Yield, moisture and their ratio, or the differences from ``own``, if exactly one reading of them adds up."""
    found = set()
    for grain in _spread(tokens[0], own is not None):
        if "." not in tokens[0] and grain != int(grain):
            continue
        for water in _spread(tokens[1], own is not None):
            for ratio in _spread(tokens[2], own is not None):
                one, two = (grain, water) if own is None else (own[0] - grain, own[1] - water)
                if not (70 <= one <= 320 and 11 <= two <= 36):
                    continue
                miss = one / two - ratio if own is None else own[0] / own[1] - one / two - ratio
                if abs(miss) <= (0.12 if own is None else 0.09):
                    found.add((round(one, 1), round(two, 2)))
    return found.pop() if len(found) == 1 else None


def crosses(readings: Sequence[str], line: str) -> List[Row]:
    """Holden's: a cross of the line, then "Compared to:" other crosses, printed as the line's cross less the other.

    The parents of every hybrid are printed. Yield, moisture and their ratio must add up in each row;
    lodging, heights and test weight count when two readings agree.
    """
    votes: Dict[tuple, Counter] = {}
    rest: Dict[tuple, Dict[str, Counter]] = {}
    for text in readings:
        lines = text.split("\n")
        own, mine = None, ""
        inside = False
        for i, raw in enumerate(lines):
            if re.search(r"(?i)Y/M|a hybrid having|hybrids having|as one inbred", raw):
                inside = True
            found = _CROSS.match(raw)
            sold = re.match(r"\W*P[il]oneer\s+(\d{4})", raw) if not found else None
            if not inside or not found and not sold:
                continue
            tail = raw[(found or sold).end():]
            if sold:
                name = "P" + sold.group(1)
            else:
                male = found.group(2)
                if not male or number(male) and not re.match(r"\s*[xX]", tail) and len(tail.split()) < 7:
                    tail = raw[found.end(1):].lstrip().lstrip("xX")
                    male = next((m.group(1) for later in lines[i + 1:i + 3]
                                 if (m := re.match(r"[\W_]*(?:\w\s)?([A-Z]{2,3}\d+[A-Z0-9]*)\b", later))), "")
                if not male:
                    continue
                name = hybrid_name(found.group(1)) + " x " + hybrid_name(male)
            tokens = [t for t in re.sub(r"[«=~|_]|(?<=\d)[.,]?[—-]s:?|(?<=\d)(?=[-—+]\d)", " ", tail).split() if re.search(r"\d|^[—-]$|^O$", t)]
            if len(tokens) < 3:
                continue
            first = _fits(tokens, None) if not re.match(r"[+-]", tokens[0]) else None
            if first and line.upper() in name.upper():
                own, mine, key = first, name, (name, "", *first)
                base = tokens
            elif own:
                other = _fits(tokens, own)
                if not other:
                    continue
                key = mine, name, *own, *other
            else:
                continue
            votes.setdefault(key, Counter())[1] += 1
            if len(tokens) >= 8:
                for code, token, top in zip(("stalk_lodging", "root_lodging", "dropped_ears", "plant_height", "ear_height", "test_weight"),
                                            tokens[3:9], base[3:9] if len(base) >= 9 or len(tokens) < 9 else ()):
                    a, b = number(top.replace("O", "0")), number(token.replace("O", "0"))
                    if a and b and not (code == "test_weight" and "." not in token):
                        value = a[0] if key[1] == "" else round(a[0] - b[0], 1)
                        rest.setdefault(key, {}).setdefault(code, Counter())[value] += 1
    out, seen = [], set()
    for key in votes:
        entry, mine = (key[1], False) if key[1] else (key[0], True)
        trial = f"{key[0]} at {key[2]:g} bu/ac"
        grain, water = key[-2:]
        if (trial, entry, grain) in seen:
            continue
        seen.add((trial, entry, grain))
        out += [Row(trial, entry, mine, True, "yield", grain, "bu/ac", 0), Row(trial, entry, mine, True, "moisture", water, "%", 0)]
        for code, counts in rest.get(key, {}).items():
            value, n = counts.most_common(1)[0]
            low, high = {"plant_height": (60, 145), "ear_height": (20, 75), "test_weight": (45, 65)}.get(code, (0, 60))
            if n < 2 or not low <= value <= high:
                continue
            tall = code.endswith("height")  # printed in inches, though some headings say cm
            out.append(Row(trial, entry, mine, True, code, round(value * 2.54, 1) if tall else value,
                           "cm" if tall else "lb/bu" if code == "test_weight" else "%", 0))
    return out if any(not r.own for r in out) else []


def testcross(readings: Sequence[str], line: str) -> List[Row]:
    return (ratio_trials(readings, line) or deviation_trials(readings) or paired_hybrids(readings, line)
            or commercial_columns(readings, line) or crosses(readings, line)
            or plain_rows(readings, line))
