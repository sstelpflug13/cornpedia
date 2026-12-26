"""USDA seed bank records and ear photos for lines, as links only.

``data/curated/grin_photos.csv`` holds each line's accession and, where the seed bank
has one, the path of a small ear photo. No image is stored or copied here: the
reader's browser asks the seed bank for the one photo on the page.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from typing import Dict, NamedTuple, Optional

from cornpedia.config import ROOT
from cornpedia.files import Stamp, file_stamp
from cornpedia.names import name_key

PHOTOS = ROOT / "data" / "curated" / "grin_photos.csv"
SITE = "https://npgsweb.ars-grin.gov/gringlobal/"


class Accession(NamedTuple):
    pi: str
    grin_id: str
    photo: str  # path under the site's image folder, or ""

    @property
    def record_url(self) -> str:
        return "{}accessiondetail?id={}".format(SITE, self.grin_id)

    @property
    def photos_url(self) -> str:
        return "{}ImgDisplay.aspx?id={}".format(SITE, self.grin_id)

    @property
    def photo_url(self) -> Optional[str]:
        return "{}uploads/images/{}".format(SITE, self.photo) if self.photo else None


@lru_cache(maxsize=1)
def _read(_stamp: Stamp) -> Dict[str, Accession]:
    if not PHOTOS.exists():
        return {}
    with PHOTOS.open(encoding="utf-8", newline="") as handle:
        return {
            name_key(row["line"]): Accession(row["pi"], row["grin_id"], row["ear_photo"])
            for row in csv.DictReader(handle)
        }


def _accessions() -> Dict[str, Accession]:
    return _read(file_stamp(PHOTOS))


def accession(line_name: str) -> Optional[Accession]:
    return _accessions().get(name_key(line_name))
