"""Patent / PVP status as of a given date."""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

from cornpedia.db import connect_read_only
from cornpedia.files import Stamp, file_stamp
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


def protection_ends(conn: sqlite3.Connection) -> Dict[int, dict]:
    """Per line, each patent's and certificate's (end, abandoned), and whether an application is pending."""
    by: Dict[int, dict] = defaultdict(lambda: {"patent": [], "pvp": [], "pending": False})
    for iid, kind, abandoned, number, applied, ends, certified in conn.execute(
        "SELECT inbred_id, kind, abandoned, number, application_date, "
        "CASE WHEN kind='patent' THEN IFNULL(expiration_date, term_expiration_date) ELSE expiration_date END, "
        "IFNULL(certification_date, issue_date) FROM protection WHERE inbred_id IS NOT NULL"
    ):
        end, gone = parse_date(ends), bool(abandoned)
        if kind == "patent":
            end = patent_expiry(end, number, parse_date(applied))
        elif pvp_is_pending(end, certified, gone):
            by[iid]["pending"] = True
            continue
        by[iid][kind].append((end, gone))
    return by


def today() -> date:
    """The date that pages count from. Never before the records' own date, whatever the clock says."""
    return max(AS_OF, date.today())


@lru_cache(maxsize=4)
def _ended(path: str, _stamp: Stamp, day: date) -> Tuple[Tuple[int, str, str, str], ...]:
    """(line, status, patent status, certificate status) for lines whose status moved since it was stored."""
    conn = connect_read_only(Path(path))
    try:
        ends = protection_ends(conn)
        out = []
        for iid, *stored in conn.execute(
            "SELECT id, protection_status, patent_status, pvp_status FROM inbreds "
            "WHERE patent_status='on-patent' OR pvp_status='on-pvp'"
        ):
            rec = ends[iid]
            now = classify_protection(rec["patent"], rec["pvp"], as_of=day, pvp_pending=rec["pending"])
            if list(now) != stored:
                out.append((iid, *now))
        return tuple(out)
    finally:
        conn.close()


def bring_up_to_date(conn: sqlite3.Connection, day: Optional[date] = None) -> int:
    """Let this connection read each line's status as of ``day``. Returns how many lines moved.

    The file is not changed. A temporary view named ``inbreds`` stands in front of the table, so
    every query on this connection sees the same status. Records added after the file was built are
    still missing.
    """
    path = conn.execute("PRAGMA main.database_list").fetchone()[2]
    moved = _ended(path, file_stamp(Path(path)), day or today())
    if not moved:
        return 0
    conn.execute("CREATE TEMP TABLE status_now (id INTEGER PRIMARY KEY, protection_status, patent_status, pvp_status)")
    conn.executemany("INSERT INTO status_now VALUES (?,?,?,?)", moved)
    columns = ", ".join(
        "IFNULL((SELECT n.{0} FROM status_now n WHERE n.id=i.id), i.{0}) AS {0}".format(c)
        if c in ("protection_status", "patent_status", "pvp_status") else "i.{0} AS {0}".format(c)
        for c in (r[1] for r in conn.execute("PRAGMA main.table_info(inbreds)"))
    )
    conn.execute("CREATE TEMP VIEW inbreds AS SELECT {} FROM main.inbreds i".format(columns))
    conn.commit()
    return len(moved)
