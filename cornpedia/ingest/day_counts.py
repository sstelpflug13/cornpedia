"""Did a certificate count its days and heat units from planting or from emergence?

USDA's form prints "From emergence to 50% of plants in silk", but many applicants filled in days
from planting and said so elsewhere on the form, or not at all. Heat units tell: a corn plant
collects about 22 to 24 a day in June and July, and only 17 to 20 a day when the cool weeks between
planting and emergence are counted as well.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable

FROM_PLANTING, UNCLEAR = "from planting", "start unclear"
TRAITS = ("days_to_silk", "days_to_pollen", "gdu_silk", "gdu_pollen")
COOL_START = 20.0  # heat units a day
HOLDEN_DEKALB_UNTIL = 2010  # every one of their certificates up to here runs at the planting rate

_SAID = re.compile(
    r"calculated from (?:the )?(?:(?:date|time) of )?planting|measured from (?:the )?time of planting"
    r"|(?:emergence|shed) (?:as measured )?from (?:the )?time of planting|heat units after planting"
    r"|GDU.{0,3}s from planting to 50|values are summed from planting", re.I)


def year(certificate: str) -> int:
    return int(certificate[:4]) if len(certificate) == 9 else 1900 + int(certificate[:2])


def says_planting(text: str) -> bool:
    return bool(_SAID.search(re.sub(r"\s+", " ", text)))


def heat_per_day(values: Dict[str, float]) -> Iterable[float]:
    for stage in ("silk", "pollen"):
        days, heat = values.get("days_to_" + stage), values.get("gdu_" + stage)
        if days and heat:
            yield heat / days


def start_of_count(printed: str, text: str, values: Dict[str, float], certificate: str, holden_or_dekalb: bool) -> str:
    """The basis to file, from what the form prints, says elsewhere and implies."""
    if printed == FROM_PLANTING or says_planting(text):
        return FROM_PLANTING
    rates = list(heat_per_day(values))
    if rates and max(rates) < COOL_START or holden_or_dekalb and year(certificate) <= HOLDEN_DEKALB_UNTIL:
        return UNCLEAR
    return printed
