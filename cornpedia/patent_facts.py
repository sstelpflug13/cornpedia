"""What each patent on a line prints on its face: seed deposit, dates and inventors."""

from __future__ import annotations

import html
import re
import sqlite3
from datetime import timedelta
from typing import Dict, List, Optional

from cornpedia.status import parse_date

PDF = "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}"
SPLIT = "; "


def tidy_accession(raw: Optional[str]) -> Optional[str]:
    """One spelling per seed deposit, with the depository in front.

    PTA numbers are ATCC's current patent series. ATCC used plain numbers of five or six
    digits before 1999, but some Bayer patents drop the PTA from numbers near 10,000. Nine digits starting with a year are from NCMA at Bigelow Laboratory.
    """
    text = re.sub(r"[\s*]", "", raw or "").upper()
    text = re.sub(r"^PTA([-.]?)[LI](?=\d)", r"PTA\g<1>1", text)
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    if text.startswith("NCIMB"):
        return "NCIMB " + digits
    if text.startswith("PTA") or "PTA-" in text:
        return "PTA-" + digits
    if len(digits) == 9 and digits.startswith("20"):
        return "NCMA " + digits
    if len(digits) == 5 and digits.startswith("1"):
        return "PTA-" + digits
    if len(digits) in (5, 6) and (text == digits or text.startswith("ATCC")):
        return "ATCC " + digits
    return (raw or "").strip()


def inventor_names(raw: Optional[str]) -> List[str]:
    """Names in reading order, from "Meis; Shane - Peters; David W. - . - ." or "Shane Meis; David W. Peters"."""
    text = (raw or "").strip()
    if not re.search(r" - |^\.", text):
        return [n.strip() for n in text.split(";") if n.strip()]
    names = []
    for part in text.split(" - "):
        part = part.strip()
        if not part.strip(". ") or part.lower().replace(" ", "").strip(".") == "et.al":
            continue
        last, _, first = part.partition(";")
        last, _, suffix = last.partition(",")
        name = " ".join(filter(None, (first.strip(), last.strip())))
        names.append(name + (", " + suffix.strip() if suffix.strip() else ""))
    return names


def facts_of(conn: sqlite3.Connection, inbred_ids: List[int]) -> Dict[int, List[dict]]:
    """Each line's patents, oldest first. A patent recorded twice is listed once."""
    out: Dict[int, List[dict]] = {}
    marks = ",".join("?" * len(inbred_ids))
    for iid, number, accession, issued, ends, term, disclaimed, inventors in conn.execute(
        "SELECT inbred_id, number, accession_no, issue_date, expiration_date, term_expiration_date, "
        "terminal_disclaimer, inventors FROM protection WHERE kind='patent' AND IFNULL(number,'') != '' "
        "AND inbred_id IN ({}) ORDER BY issue_date, number".format(marks), list(inbred_ids),
    ):
        if any(p["number"] == number for p in out.get(iid, [])):
            continue
        ended, full = parse_date(ends), parse_date(term)
        out.setdefault(iid, []).append({
            "number": number, "accession": accession, "issued": issued, "expires": ends or term,
            "full_term": term if ended and full and full - ended > timedelta(days=1) else None,
            "disclaimed": bool(disclaimed), "inventors": inventor_names(inventors),
        })
    return out


def summary(patents: List[dict]) -> Dict[str, Optional[str]]:
    """A line's patents in one table row: every deposit and inventor, the first issue and the last end."""
    def every(values):
        return SPLIT.join(dict.fromkeys(v for v in values if v)) or None

    issued = [p["issued"] for p in patents if p["issued"]]
    ends = [p["expires"] for p in patents]
    return {
        "accession": every(p["accession"] for p in patents),
        "patent_issued": min(issued) if issued else None,
        "patent_expires": max(ends) if ends and all(ends) else None,
        "inventors": every(n for p in patents for n in p["inventors"]),
    }


def _expiry(patent: dict) -> str:
    if not patent["expires"]:
        return "Not on file"
    notes = []
    if patent["full_term"]:
        notes.append("unpaid fees ended it early, full term {}".format(patent["full_term"]))
    if patent["disclaimed"]:
        notes.append("may end sooner, part of the term was disclaimed")
    return patent["expires"] + "".join('<br><span class="muted">{}</span>'.format(n) for n in notes)


def facts_html(patents: List[dict]) -> str:
    rows = "".join(
        '<tr style="white-space:nowrap"><td><a href="{}" target="_blank" rel="noopener">US {}</a></td><td>{}</td><td>{}</td><td>{}</td><td style="white-space:normal;min-width:14rem">{}</td></tr>'.format(
            html.escape(PDF.format(p["number"]), quote=True), html.escape(p["number"]),
            html.escape(p["accession"] or "Not on file"), html.escape(p["issued"] or "Not on file"), _expiry(p),
            html.escape(", ".join(p["inventors"])) or "Not on file")
        for p in patents)
    return (
        '<div class="cmp-wrap"><table class="cmp cmp-small"><thead><tr><th>Patent</th><th>Accession no.</th><th>Issued</th>'
        "<th>Expires</th><th>Inventors</th></tr></thead><tbody>{}</tbody></table></div>".format(rows)
    ) if rows else ""
