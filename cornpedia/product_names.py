"""Product names a hybrid was sold or registered under, matched to its patented code.

``data/curated/product_names.csv`` holds one row per name and public record. The match comes
from seed certification lists (USDA and OECD print the breeder's code as a synonym) and from
the EU plant variety office (breeder's reference). ``hybrid`` is blank when the code has no
US hybrid patent on file here. Read from the file, so the database needs no rebuild.
"""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from cornpedia.config import DATA
from cornpedia.files import Stamp, file_stamp
from cornpedia.names import name_key

NAMES_CSV = DATA / "curated" / "product_names.csv"
SOURCES = {
    "usda": ("USDA list of varieties for OECD certification",
             "https://apps.ams.usda.gov/oecdvarietalsearch/VarietyInfo.aspx?variety={}"),
    "oecd": ("OECD list of varieties",
             "https://www.niab.com/oecdv2/variety/details/{}/fullspecieslist/1/1/vs/6/15/0"),
    "cpvo": ("EU plant variety office register",
             "https://online.plantvarieties.eu/publicConsultationDetails?registerId={}"),
}
_PIONEER = re.compile(r"^(P\d{4})([A-Z]+)$")


def _key(value: object) -> str:
    return re.sub(r"[^A-Z0-9]", "", name_key(value) or "")


@lru_cache(maxsize=1)
def _read(_stamp: Stamp) -> Tuple[Dict[str, str], ...]:
    with open(NAMES_CSV, newline="", encoding="utf-8") as handle:
        return tuple(csv.DictReader(handle))


def product_rows() -> Tuple[Dict[str, str], ...]:
    return _read(file_stamp(NAMES_CSV))


def source_link(row: Dict[str, str]) -> Tuple[str, str]:
    label, url = SOURCES[row["source"]]
    return label, url.format(row["record"])


def names_for(hybrid: str) -> List[Dict[str, str]]:
    """Every record that names this patented hybrid."""
    return [r for r in product_rows() if r["hybrid"] == hybrid]


def sold_as() -> Dict[str, str]:
    """Patented hybrid -> its product names, for tables."""
    return _sold_as(file_stamp(NAMES_CSV))


@lru_cache(maxsize=1)
def _sold_as(_stamp: Stamp) -> Dict[str, str]:
    out: Dict[str, List[str]] = {}
    for row in product_rows():
        if row["hybrid"] and row["product"] not in out.setdefault(row["hybrid"], []):
            out[row["hybrid"]].append(row["product"])
    return {hybrid: ", ".join(names) for hybrid, names in out.items()}


def hybrids_matching(q: str) -> List[str]:
    """Patented hybrids with a product name that contains ``q``."""
    key = _key(q)
    return sorted({r["hybrid"] for r in product_rows() if r["hybrid"] and key in _key(r["product"])}) if key else []


def decode(product: str) -> Tuple[Optional[str], List[Dict[str, str]]]:
    """(how sure, records) for a product name.

    "listed": this exact name is on a public list. "other version": only another trait version
    is (P1197AM -> P1197). Versions usually share one hybrid, but 7 of the 47 Pioneer products
    listed in several versions do not (P9400 and P9400Y differ), so that match needs checking.
    """
    key = _key(product)
    rows = [r for r in product_rows() if _key(r["product"]) == key] if key else []
    if rows:
        return "listed", rows
    base = _PIONEER.match(key)
    stem = base.group(1) if base else key if re.fullmatch(r"P\d{4}", key) else None
    if stem:
        rows = [r for r in product_rows() if re.fullmatch(stem + "[A-Z]*", _key(r["product"]))]
    return ("other version", rows) if rows else (None, [])
