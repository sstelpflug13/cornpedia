"""Patent / PVP status as of a given date."""

from __future__ import annotations

from datetime import date, datetime
from typing import Iterable, Optional, Tuple

from cornpedia.config import AS_OF
from cornpedia.names import is_missing


def parse_date(value: object) -> Optional[date]:
    if is_missing(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in (
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%m/%d/%Y",
        "%m/%d/%y",
        "%Y/%m/%d",
        "%d-%b-%Y",
        "%b %d, %Y",
    ):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    try:
        import pandas as pd

        ts = pd.to_datetime(text, errors="coerce")
        if ts is not None and not pd.isna(ts):
            return ts.date()
    except Exception:
        pass
    return None


def iso(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def _active(expiration: Optional[date], abandoned: bool, as_of: date) -> bool:
    if abandoned:
        return False
    if expiration is None:
        return False
    return expiration >= as_of


def classify_protection(
    patent_expirations: Iterable[Tuple[Optional[date], bool]],
    pvp_expirations: Iterable[Tuple[Optional[date], bool]],
    as_of: date = AS_OF,
    has_patent_record: bool = False,
    has_pvp_record: bool = False,
    pvp_pending: bool = False,
) -> Tuple[str, str, str]:
    """Return (protection_status, patent_status, pvp_status).

    protection_status is one of:
      on-patent, on-pvp, off-patent, ex-pvp, never-protected, pending-pvp
    """
    patents = list(patent_expirations)
    pvps = list(pvp_expirations)
    any_patent_active = any(_active(exp, abd, as_of) for exp, abd in patents)
    any_pvp_active = any(_active(exp, abd, as_of) for exp, abd in pvps)
    had_patent = has_patent_record or bool(patents)
    had_pvp = has_pvp_record or bool(pvps)

    if any_patent_active:
        patent_status = "on-patent"
    elif had_patent:
        patent_status = "off-patent"
    else:
        patent_status = "none"

    if any_pvp_active:
        pvp_status = "on-pvp"
    elif pvp_pending and not had_pvp:
        pvp_status = "pending"
    elif had_pvp:
        pvp_status = "ex-pvp"
    else:
        pvp_status = "none"

    if any_patent_active:
        protection = "on-patent"
    elif any_pvp_active:
        protection = "on-pvp"
    elif had_patent:
        protection = "off-patent"
    elif pvp_pending:
        protection = "pending-pvp"
    elif had_pvp:
        protection = "ex-pvp"
    else:
        protection = "never-protected"

    return protection, patent_status, pvp_status


def abandoned_flag(value: object) -> bool:
    if is_missing(value):
        return False
    text = str(value).strip().lower()
    if text in {"0", "false", "no"}:
        return False
    return True
