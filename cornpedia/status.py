"""Patent / PVP status as of a given date."""

from __future__ import annotations

import re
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


# US 10,000,000 issued on 19 June 2018. A patent runs 20 years from filing, so
# one numbered above it is still inside its term unless a fee lapse is on file.
RECENT_PATENT_NUMBER = 10_000_000


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def patent_expiry(
    expiration: Optional[date],
    number: object = None,
    application_date: Optional[date] = None,
) -> Optional[date]:
    """Recorded expiry, or the nominal 20-year term when none is on file.

    Without a filing date, a recent number still shows that the term is running.
    The date returned is then only a stand-in, for the status and never for display.
    """
    if expiration is not None:
        return expiration
    if application_date is not None:
        return add_years(application_date, 20)
    digits = re.sub(r"\D", "", str(number or ""))
    if digits and int(digits) >= RECENT_PATENT_NUMBER:
        return date(2035, 1, 1)
    return None


def pvp_is_pending(expiration, certified, abandoned: bool) -> bool:
    """An application with no certificate, expiry or withdrawal is still pending."""
    return not abandoned and expiration is None and certified is None


def classify_protection(
    patent_expirations: Iterable[Tuple[Optional[date], bool]],
    pvp_expirations: Iterable[Tuple[Optional[date], bool]],
    as_of: date = AS_OF,
    has_patent_record: bool = False,
    has_pvp_record: bool = False,
    pvp_pending: bool = False,
    known_public: bool = True,
) -> Tuple[str, str, str]:
    """Return (protection_status, patent_status, pvp_status).

    protection_status is one of:
      on-patent, on-pvp, pending-pvp, off-patent, ex-pvp, never-protected, no-record

    ``no-record`` means that no patent or PVP is on file here. It is not evidence
    that a company line is free to use, so only public lines are never-protected.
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
    elif pvp_pending:
        pvp_status = "pending"
    elif had_pvp:
        pvp_status = "ex-pvp"
    else:
        pvp_status = "none"

    if any_patent_active:
        protection = "on-patent"
    elif any_pvp_active:
        protection = "on-pvp"
    elif pvp_pending:
        protection = "pending-pvp"
    elif had_patent:
        protection = "off-patent"
    elif had_pvp:
        protection = "ex-pvp"
    else:
        protection = "never-protected" if known_public else "no-record"

    return protection, patent_status, pvp_status


def abandoned_flag(value: object) -> bool:
    if is_missing(value):
        return False
    text = str(value).strip().lower()
    if text in {"0", "false", "no"}:
        return False
    return True
