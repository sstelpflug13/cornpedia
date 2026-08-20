"""Ingest CPIS exports the user drops into data/imports/cpis/.

I cannot drive a logged-in Chrome tab from this environment (macOS blocks
Apple Events to Chrome). Export from CPIS (CSV/XLSX) and place files here.
Expected useful columns (any subset): variety/inbred name, pedigree, patent
number, PVP number, dates, heterotic group, hybrids, other parent.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

import pandas as pd

from cornpedia.config import CPIS_IMPORT
from cornpedia.names import canonicalize_org, is_missing
from cornpedia.status import abandoned_flag, iso, parse_date
from cornpedia.config import AS_OF


def list_exports(folder: Path = None) -> List[Path]:
    folder = Path(folder or CPIS_IMPORT)
    if not folder.exists():
        return []
    out = []
    for pat in ("*.csv", "*.xlsx", "*.xls"):
        out.extend(sorted(folder.glob(pat)))
    return out


def _pick(rec, *names):
    lower = {str(k).lower().strip(): k for k in rec}
    for name in names:
        key = lower.get(name.lower())
        if key is not None and not is_missing(rec.get(key)):
            return rec.get(key)
    return None


def ingest_cpis_exports(cat, src_id: int) -> int:
    n = 0
    for path in list_exports():
        if path.suffix.lower() == ".csv":
            df = pd.read_csv(path)
        else:
            df = pd.read_excel(path)
        df.columns = [str(c).strip() for c in df.columns]
        for rec in df.to_dict("records"):
            name = _pick(rec, "Inbred_Variety", "Variety", "Inbred", "Variety Name", "inbred_variety")
            if is_missing(name):
                continue
            iid = cat.ensure(
                name,
                other_id=str(_pick(rec, "Other_ID_1", "Other ID", "Other Name") or "") or None,
                het=str(_pick(rec, "Heterotic_Group", "Heterotic", "Heterotic Group") or "") or None,
                origin=str(_pick(rec, "Germplasm_Origin", "Origin", "Assignee") or "") or None,
                pedigree=str(_pick(rec, "Pedigree", "Parental Pedigree") or "") or None,
                maturity=str(_pick(rec, "Maturity", "RM") or "") or None,
                usage=str(_pick(rec, "Useage", "Usage", "Use") or "") or None,
                source_id=src_id,
            )
            if iid is None:
                continue
            n += 1
            pat_no = _pick(rec, "Patent_No", "Patent Number", "US Patent")
            if pat_no:
                exp = parse_date(_pick(rec, "Patent_Expiration", "Patent Expiration"))
                cat.conn.execute(
                    """
                    INSERT INTO protection (
                        inbred_id, kind, number, assignee, application_date, issue_date,
                        expiration_date, abandoned, is_active, source_id
                    ) VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        iid, "patent", str(pat_no),
                        canonicalize_org(_pick(rec, "Patent_Assignee", "Assignee")),
                        iso(parse_date(_pick(rec, "Patent_Application", "Application Date"))),
                        iso(parse_date(_pick(rec, "Patent_Issue", "Issue Date"))),
                        iso(exp),
                        1 if abandoned_flag(_pick(rec, "Abandoned_Maintenance_Fee")) else 0,
                        1 if (exp and exp >= AS_OF) else 0,
                        src_id,
                    ),
                )
    return n
