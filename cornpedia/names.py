"""Aggressive inbred / hybrid name normalization and assignee canonicalization."""

from __future__ import annotations

import re
from typing import Optional, Tuple

from cornpedia.config import MISSING_TOKENS

_XOFN = re.compile(r"\s*\(\s*\d+\s*of\s*\d+\s*\)\s*$", re.I)
_WS = re.compile(r"\s+")
_NONKEY = re.compile(r"[^A-Z0-9.\-]")
_SLUG_BAD = re.compile(r"[^a-z0-9]+")

# Display-name fixes for well-known public lines.
_DISPLAY = {
    "MO17": "Mo17",
    "OH43": "Oh43",
    "OH07": "Oh07",
    "OH40B": "Oh40B",
    "WF9": "WF9",
    "W64A": "W64A",
    "OS420": "Os420",
    "OS426": "Os426",
    "CI187-2": "CI187-2",
}


def is_missing(value: object) -> bool:
    if value is None:
        return True
    try:
        import math

        if isinstance(value, float) and math.isnan(value):
            return True
    except Exception:
        pass
    text = str(value).strip()
    return text.lower() in MISSING_TOKENS


def clean_text(value: object) -> Optional[str]:
    if is_missing(value):
        return None
    return _WS.sub(" ", str(value).strip())


def strip_xofn(name: str) -> str:
    return _XOFN.sub("", name).strip()


def name_key(value: object) -> Optional[str]:
    """Match key: uppercase, no spaces, (xofn) stripped, punctuation collapsed."""
    text = clean_text(value)
    if not text:
        return None
    text = strip_xofn(text)
    text = text.upper().replace("–", "-").replace("—", "-").replace("_", "")
    text = _WS.sub("", text)
    text = _NONKEY.sub("", text)
    return text or None


def display_name(value: object) -> Optional[str]:
    text = clean_text(value)
    if not text:
        return None
    text = strip_xofn(text)
    key = name_key(text)
    if key and key in _DISPLAY:
        return _DISPLAY[key]
    return text


def slugify(value: object) -> Optional[str]:
    key = name_key(value)
    if not key:
        return None
    slug = _SLUG_BAD.sub("-", key.lower()).strip("-")
    return slug or None


_ORG_RULES = (
    (re.compile(r"pioneer|corteva|pholden|pholdings", re.I), "Pioneer / Corteva"),
    (re.compile(r"monsanto|bayer", re.I), "Monsanto / Bayer"),
    (re.compile(r"syngenta|novartis", re.I), "Syngenta"),
    (re.compile(r"holden", re.I), "Holden's Foundation Seeds"),
    (re.compile(r"dekalb|dekalb", re.I), "DeKalb"),
    (re.compile(r"limagrain|vilmorin|agreliant", re.I), "Limagrain"),
    (re.compile(r"kws", re.I), "KWS"),
    (re.compile(r"mycogen|dow\b|agri.?genetics", re.I), "Mycogen / Agrigenetics"),
    (re.compile(r"garst", re.I), "Garst"),
    (re.compile(r"asgrow", re.I), "Asgrow"),
    (re.compile(r"golden\s*harvest", re.I), "Golden Harvest"),
    (re.compile(r"iowa\s*state", re.I), "Iowa State University"),
    (re.compile(r"university of missouri|missouri", re.I), "University of Missouri"),
    (re.compile(r"minnesota", re.I), "University of Minnesota"),
    (re.compile(r"wisconsin", re.I), "University of Wisconsin"),
    (re.compile(r"illinois", re.I), "University of Illinois"),
    (re.compile(r"nebraska|ndsu|north dakota", re.I), "Public university"),
)


# Seed companies under the parent company they ended up with; every page groups by this. Northrup King,
# Novartis and Sandoz lines are already filed under Syngenta here, and Funk was Ciba's seed company.
OWNERS = {
    "Bayer": ("DeKalb", "Monsanto", "Bayer", "Holden", "Holden's Foundation Seeds", "Asgrow"),
    "Syngenta": ("Syngenta", "Golden Harvest", "Garst", "Ciba", "Funk", "Northrup King", "Novartis", "Sandoz"),
}
_COMPANY_FOLD = {
    "Pioneer": "Pioneer",
    "Pioneer / Corteva": "Pioneer",
    "Monsanto / Bayer": "Bayer",
    "Mycogen": "Mycogen",
    "Mycogen / Agrigenetics": "Mycogen",
    "Limagrain": "Limagrain",
    "KWS": "KWS",
    **{name: parent for parent, names in OWNERS.items() for name in names},
}


def company_fold(value: object) -> Optional[str]:
    """Map germplasm_origin / assignee onto today's parent company."""
    raw = canonicalize_org(value) or clean_text(value)
    if not raw:
        return None
    if raw in _COMPANY_FOLD:
        return _COMPANY_FOLD[raw]
    for key, label in _COMPANY_FOLD.items():
        if key.lower() in raw.lower():
            return label
    return raw


_PUBLIC_ORIGIN = re.compile(
    r"\b(univ\w*|state|usda|public|canada|aes|ndsu|purdue|france|iowa|ohio|tennessee|"
    r"virginia|minnesota|mississippi|wisconsin|missouri|connecticut|illinois|indiana|"
    r"nebraska|kentucky|north carolina)\b",
    re.I,
)
_COMPANY_IN_ORIGIN = re.compile(r"pioneer|monsanto|bayer|syngenta|dekalb|corteva|holden", re.I)


def is_public_origin(value: object) -> bool:
    """True for a university, state or federal programme (not a seed company)."""
    raw = clean_text(value) or ""
    return bool(_PUBLIC_ORIGIN.search(raw)) and not _COMPANY_IN_ORIGIN.search(raw)


_RM_WORDS = {
    "VERY EARLY": 82, "EARLY": 90, "MEDIUM EARLY": 98, "MID-EARLY": 98,
    "MID EARLY": 98, "MEDIUM": 105, "MEDIUM LATE": 112, "MID-LATE": 112,
    "MID LATE": 112, "LATE": 118, "FULL": 120,
}


def parse_hybrid_rm(raw) -> Optional[float]:
    """Coerce a hybrid maturity token to a CRM number when possible."""
    text = clean_text(raw)
    if not text:
        return None
    try:
        x = float(text)
        if 70 <= x <= 130:
            return x
    except ValueError:
        pass
    key = text.upper()
    if key in _RM_WORDS:
        return float(_RM_WORDS[key])
    import re
    match = re.search(r"\b(\d{2,3})\b", text)
    if match:
        x = float(match.group(1))
        if 70 <= x <= 130:
            return x
    return None


def first_inventor(raw) -> Optional[str]:
    text = clean_text(raw)
    if not text:
        return None
    part = text.split(" - ")[0].strip(" .")
    return part or None


def rm_band(rm) -> Optional[str]:
    try:
        x = float(rm)
    except (TypeError, ValueError):
        return None
    if 75 <= x <= 87:
        return "Very early (75–87)"
    if 88 <= x <= 92:
        return "Early (88–92)"
    if 93 <= x <= 102:
        return "Mid-early (93–102)"
    if 103 <= x <= 107:
        return "Mid (103–107)"
    if 108 <= x <= 113:
        return "Mid-late (108–113)"
    if 114 <= x <= 125:
        return "Late (114–125)"
    return None


def canonicalize_org(value: object) -> Optional[str]:
    text = clean_text(value)
    if not text:
        return None
    compact = re.sub(r"\s+", " ", text.replace("  ", " "))
    for pat, label in _ORG_RULES:
        if pat.search(compact):
            return label
    return compact


_HET_PRIMARY = (
    "BSSS",
    "IODENT",
    "LANCASTER",
    "W153R",
    "UNRELATED",
    "NON-BSSS",
)


def heterotic_primary(value: object) -> Optional[str]:
    text = clean_text(value)
    if not text:
        return None
    upper = text.upper().replace(" ", "")
    for token in _HET_PRIMARY:
        if upper.startswith(token) or token in upper.split("-")[0]:
            if token == "NON-BSSS":
                return "non-BSSS"
            return {"BSSS": "BSSS", "IODENT": "Iodent", "LANCASTER": "Lancaster",
                    "W153R": "W153R", "UNRELATED": "Unrelated"}[token]
    first = text.split("-")[0].strip()
    return first or None


_RM_NUM = re.compile(r"^\s*(\d{2,3}(?:\.\d+)?)\s*$")
_RM_WORD = {
    "VERY EARLY": 80.0,
    "EARLY": 90.0,
    "MEDIUM EARLY": 100.0,
    "MEDIUM": 108.0,
    "MEDIUM LATE": 114.0,
    "LATE": 120.0,
    "VERY LATE": 128.0,
}


_RM_RANGE = re.compile(r"^\s*(\d{2,3})\s*-\s*(\d{2,3})\s*$")
WIDEST_RM_RANGE = 15  # days; the middle of a wider range says little
RM_LIMITS = (65, 130)


def maturity_range(value: object) -> Optional[Tuple[int, int]]:
    """Both ends of a printed range such as 93-97, lowest first."""
    m = _RM_RANGE.match(clean_text(value) or "")
    return tuple(sorted((int(m.group(1)), int(m.group(2))))) if m else None


def read_maturity(value: object) -> Tuple[Optional[float], Optional[str]]:
    """The relative maturity a printed value stands for, and its kind.

    The kind is ``number``, ``range`` (its middle) or ``word`` (a fixed stand-in, which can be
    several days out). A range too wide to stand for one number gives nothing.
    """
    text = clean_text(value)
    if not text:
        return None, None
    m = _RM_NUM.match(text)
    if m:
        return float(m.group(1)), "number"
    ends = maturity_range(text)
    if ends:
        low, high = ends
        if high - low > WIDEST_RM_RANGE or low < RM_LIMITS[0] or high > RM_LIMITS[1]:
            return None, None
        return (low + high) / 2, "range"
    word = _RM_WORD.get(re.sub(r"^MED\.?(?= |$)", "MEDIUM", text.upper()))
    return word, "word" if word else None


def parse_maturity_rm(value: object) -> Optional[float]:
    return read_maturity(value)[0]
