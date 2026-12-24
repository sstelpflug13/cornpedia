"""The stepped colour scale that the map and the family trees share."""

from __future__ import annotations

import math
from typing import List, Optional

RAMP = ("#6a5be0", "#2f93d0", "#34bd92", "#a9d94c", "#fff29a")  # low to high
NOT_RECORDED = "#5a5462"
RATING_STEPS = [3, 5, 7, 9]


def quantile(values: List[float], q: float) -> float:
    values = sorted(values)
    return round(float(values[min(len(values) - 1, int(q * len(values)))]), 1)


def colour_steps(values: List[float]) -> List[float]:
    """Up to four round numbers that cut the values into about equal fifths."""
    cuts = [quantile(values, q) for q in (0.2, 0.4, 0.6, 0.8)]
    room = max((cuts[-1] - cuts[0]) / 3, 0.1)
    size = 10 ** math.floor(math.log10(room))
    step = max(s * size for s in (1, 2, 5) if s * size <= room * 1.0001)
    rounded = sorted({round(round(c / step) * step, 2) for c in cuts})
    return [c for c in rounded if min(values) < c <= max(values)]


def step_colours(steps: List[float]) -> List[str]:
    """One colour per bucket; with fewer steps the darkest colours are left out."""
    return list(RAMP[len(RAMP) - 1 - len(steps):])


def colour_of(value: Optional[float], steps: List[float]) -> str:
    if value is None:
        return NOT_RECORDED
    return step_colours(steps)[sum(value >= s for s in steps)]


def step_labels(steps: List[float], unit: str = "", whole: bool = True) -> List[str]:
    def between(a, b):
        if not whole:
            return "{:g} to {:g}".format(a, b)
        return "{:g}".format(a) if b - 1 == a else "{:g} to {:g}".format(a, b - 1)

    if unit == "of 9" and whole:
        return [between(1, steps[0])] + [between(a, b) for a, b in zip(steps, steps[1:])] + [
            "{:g}".format(steps[-1])]
    return ["Under {:g}".format(steps[0])] + [between(a, b) for a, b in zip(steps, steps[1:])] + [
        "{:g} or more".format(steps[-1])]
