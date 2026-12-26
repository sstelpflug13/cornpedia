"""Every colour that stands for a heterotic group or a company, in one place.

Stiff Stalk is always pink and Non-Stiff Stalk is always blue; the families inside
Non-Stiff Stalk are shades of blue. Companies keep clear of pink and blue, so a
colour never means a group on one chart and a company on the next. Pages and
templates take their colours from here and never write them out themselves.
"""

from __future__ import annotations

import json
from typing import List, Optional

from cornpedia.analysis.trends import owner
from cornpedia.names import is_public_origin

SS, NSS, UNPLACED = "#ec6486", "#4a90e8", "#968d82"
IODENT, LANCASTER, OTHER_NSS = "#86ccff", NSS, "#4d55cf"

# By the class that ``family_tree.group_class`` gives a line.
GROUP_COLOUR = {"ft-ss": SS, "ft-iodent": IODENT, "ft-nss": NSS, "": UNPLACED}
POOL_COLOUR = {"SS": SS, "NSS": NSS}
# The map's five groups, in the order ``galaxy.GROUPS`` numbers them.
MAP_COLOURS = (SS, IODENT, LANCASTER, OTHER_NSS, UNPLACED)

FOUNDER_GROUP_COLOUR = dict(zip(
    ("Stiff Stalk", "Iodent", "Lancaster", "Other Non-Stiff Stalk", "Not placed"), MAP_COLOURS))

# Shades of one group, for several founders or lines of that group side by side.
SHADES = {
    "SS": (SS, "#f9b9c8", "#a83256", "#f58fa8", "#7d2440", "#ffdbe3"),
    "Iodent": (IODENT, "#4fa3d1", "#c9e8ff", "#6ab4e0"),
    "NSS": (NSS, "#2a5f9e", "#7fb2f2", "#1f4678", "#5f86b8", "#3a74c4"),
    "Other NSS": (OTHER_NSS, "#8b90ea", "#353b96", "#a9adf3"),
    "": (UNPLACED, "#cfc6b8", "#665f57", "#b0a698"),
}

PUBLIC, OTHER, UNKNOWN = "Public", "Other companies", "Not recorded"
# One colour for each parent company, checked to stay apart in red-green colour blindness.
COMPANY_COLOUR = {
    "Pioneer": "#78bf8c", "Bayer": "#ec9127", "Syngenta": "#af61dd", "Mycogen": "#e5d53b",
    "Limagrain": "#77f8df", "KWS": "#b22c2f",
    PUBLIC: "#e9dcc3", OTHER: "#8d8578", UNKNOWN: "#4a4452",
}


def parent_company(origin: Optional[str]) -> str:
    """The company a line belongs to today, one of the names in ``COMPANY_COLOUR``."""
    if is_public_origin(origin) or origin == "OFSI":  # OFSI released Ohio's public lines, such as Oh43
        return PUBLIC
    name = owner(origin)
    return name if name in COMPANY_COLOUR else OTHER


def company_colour(origin: Optional[str]) -> str:
    return COMPANY_COLOUR[parent_company(origin)]


def founder_group(pool: Optional[str], heterotic: Optional[str]) -> str:
    """One of the names in ``FOUNDER_GROUP_COLOUR``."""
    if pool == "SS":
        return "Stiff Stalk"
    if pool != "NSS":
        return "Not placed"
    return {"Iodent": "Iodent", "Lancaster": "Lancaster", "LANC": "Lancaster"}.get(heterotic, "Other Non-Stiff Stalk")


def shade_family(pool: Optional[str], group_class: str) -> str:
    return "Iodent" if group_class == "ft-iodent" else pool if pool in ("SS", "NSS") else ""


def line_colours(families: List[str]) -> List[str]:
    """One colour per line or founder, given its ``SHADES`` family: its group's colour, then further shades."""
    used, out = {}, []
    for family in families:
        k = used[family] = used.get(family, -1) + 1
        out.append(SHADES[family][k % len(SHADES[family])])
    return out


def paint(template: str) -> str:
    """Put the group colours into a page template or stylesheet."""
    for mark, value in (
        ("@SS@", SS), ("@NSS@", NSS), ("@IODENT@", IODENT), ("@UNPLACED@", UNPLACED),
        ("@MAP@", json.dumps(MAP_COLOURS)), ("@SHADES@", json.dumps(list(SHADES.values()))),
    ):
        template = template.replace(mark, value)
    return template
