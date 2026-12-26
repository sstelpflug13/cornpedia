"""Days and heat units to flowering as inbred patents print them.

The companies word the same four rows differently: "Emergence to 50% of plants in silk  62 1290"
(Pioneer, Holden, DeKalb), "50% Silk (GDU from Planting) 1440" (Mycogen), "HU to 50% Silk from
planting 1419 1384 1434" (Syngenta, the line first) and "69 1089.0 from emergence to 50% of plants
in silk" (the USDA form). A value counts when the full-page and the half-page reading both give it.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

from cornpedia.ingest.day_counts import COOL_START, heat_per_day

DAYS, HEAT = (40, 99), (800, 2000)
EMERGENCE, PLANTING = "from emergence", "from planting"

_NUMBERS = r"[\W_]{0,6}(?P<numbers>(?:\d[\d.,]*[\s|]*){1,4})"
_AFTER = tuple(re.compile(p + _NUMBERS, re.I) for p in (
    r"(?:(?P<start>emergence|planting) )?(?:to 50 ?% )?(?:of )?plants in (?P<stage>silk|pollen)(?: shed)?",
    r"50 ?% (?:of )?(?P<stage>silk|pollen) \((?:GDU|days) from (?P<start>planting|emergence)\)",
    r"(?:GD[A-Za-z]{1,3}|days) from (?P<start>emergence|planting) to 50 ?% (?P<stage>silk|pollen)(?: shed)?",
    r"(?:HU|days) to 50 ?% (?:plants )?(?P<stage>silk|slk|pollen)(?: shed(?:ding)?)?(?: from)?(?: (?P<start>planting))?",
))
_BEFORE = re.compile(
    r"(?<![\d.])(?P<numbers>(?:\d[\d.,]*[\s|_]+){1,2})(?:days )?from (?P<start>emergence|planting) to 50 ?% (?:of )?plants in (?P<stage>silk|pollen)", re.I)


def _numbers(text: str) -> List[float]:
    out = []
    for token in re.findall(r"\d[\d.,]*", text):
        token = re.sub(r"^(\d),(\d{3})", r"\1\2", token.rstrip(".,"))
        if not re.fullmatch(r"\d+(?:\.\d+)?", token):
            break
        out.append(float(token))
    return out


def _own(numbers: List[float]) -> Tuple[Optional[float], Optional[float]]:
    """The line's days and heat units; the numbers after them belong to other lines."""
    first = numbers[0] if numbers else 0
    if HEAT[0] <= first <= HEAT[1]:
        return None, first
    if DAYS[0] <= first <= DAYS[1]:
        second = numbers[1] if len(numbers) > 1 else 0
        return first, second if HEAT[0] <= second <= HEAT[1] else None
    return None, None


def flowering(lines: Iterable[str]) -> Dict[Tuple[str, Optional[str]], Tuple[float, tuple]]:
    """{(trait, start of the count): (value, the numbers of its row)} from one reading.

    The start is None where the reading lost that word. A trait read two ways is left out.
    """
    found: Dict[Tuple[str, Optional[str]], dict] = {}
    lines = [re.sub(r"\s+", " ", line).strip() for line in lines]
    for line, *below in zip(lines, lines[1:] + [""], lines[2:] + ["", ""]):
        hits = [m for pattern in _AFTER for m in pattern.finditer(line)] or list(_BEFORE.finditer(line))
        for m in hits:
            numbers = _numbers(m.group("numbers"))
            start = (m.group("start") or "").lower()
            if not start and re.match(r"(?:HU|days) to", m.group(0), re.I) and any(
                    re.match(r"\W*(?:shed(?:ding)? )?(?:from )?planting\b", text, re.I) for text in below):
                start = "planting"  # the label runs over two lines
            stage = "pollen" if m.group("stage").lower() == "pollen" else "silk"
            label = m.group(0)[:m.start("numbers") - m.start()]
            heat, days = re.search(r"GD[A-Z]|\bHU\b", label, re.I), re.search(r"\bdays\b", label, re.I)
            for code, value in zip(("days_to_" + stage, "gdu_" + stage), _own(numbers)):
                # a row named for one of the two holds nothing of the other, however small its number
                if value is not None and not (heat and code.startswith("days_")) and not (days and code.startswith("gdu_")):
                    found.setdefault((code, start and "from " + start or None), {})[value] = tuple(numbers)
    return {key: next(iter(values.items())) for key, values in found.items() if len(values) == 1}


def _holds(lines: Iterable[str], row: tuple) -> bool:
    """Whether a reading has this run of numbers; a half page often cuts off the label before it."""
    if len(row) < 2 or max(row) < HEAT[0]:
        return False
    return any(tuple(_numbers(run)[:len(row)]) == row for line in lines
               for run in re.findall(r"(?<![\d.])\d[\d.,]*(?:\s+\d[\d.,]*)+", line))


def agreed(full: List[str], half: List[str]) -> Dict[str, Tuple[float, str]]:
    """{trait: (value, start of the count)} given alike by both readings of a patent."""
    readings = (flowering(full), half), (flowering(half), full)
    out: Dict[str, set] = {}
    for (one, others), (other, _) in (readings, readings[::-1]):
        for (code, start), (value, row) in one.items():
            rival = {v for (c, _), (v, _) in other.items() if c == code}
            if start and (rival == {value} or not rival and _holds(others, row)):
                out.setdefault(code, set()).add((value, start))
    return {code: found.pop() for code, found in out.items() if len(found) == 1}


def start_unclear(values: Dict[str, Tuple[float, str]]) -> bool:
    """Whether the heat units a day say that a count printed as from emergence began at planting."""
    rates = list(heat_per_day({code: v for code, (v, start) in values.items() if start == EMERGENCE}))
    return bool(rates) and max(rates) < COOL_START
