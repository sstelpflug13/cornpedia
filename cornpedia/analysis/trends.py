"""How a trait has changed in lines filed for protection, by pool, maturity and decade."""

from __future__ import annotations

import sqlite3
from statistics import mean, stdev
from typing import List, Optional

import pandas as pd

from cornpedia.analysis.families import firm
from cornpedia.analysis.measured import DISEASE, EAR, PLANT, Measured

MATURITY = (("Early, 75 to 92 RM", 75, 92), ("Mid, 93 to 105 RM", 93, 105), ("Late, 106 to 120 RM", 106, 120))
TRAITS = {**EAR, **PLANT, **DISEASE}
MIN_LINES = 5  # fewer lines than this and no average is given


def maturity_group(rm: Optional[float]) -> Optional[str]:
    if rm is None:
        return None
    return next((name for name, low, high in MATURITY if low <= round(rm) <= high), None)


def trait_lines(conn: sqlite3.Connection, measured: Measured) -> pd.DataFrame:
    """One row per line and trait, for lines with a pool, a maturity from 75 to 120 and a filing date."""
    rows = conn.execute(
        """SELECT i.id, i.display_name, i.slug, i.pool, i.germplasm_origin, i.maturity_rm,
                  MIN(COALESCE(NULLIF(p.application_date,''), NULLIF(p.issue_date,''), NULLIF(p.certification_date,'')))
           FROM inbreds i JOIN protection p ON p.inbred_id=i.id
           WHERE i.pool IN ('SS','NSS') AND i.is_stub=0 AND IFNULL(i.g2f_context, 0)=0
             AND i.maturity_rm IS NOT NULL GROUP BY i.id""").fetchall()
    out = []
    for iid, name, slug, pool, origin, rm, filed in rows:
        group = maturity_group(rm)
        if group is None or not filed:
            continue
        for code in TRAITS:
            value = measured.values.get(("line", code), {}).get(iid)
            if value is not None:
                out.append((code, name, slug, pool, firm(origin) or "Not recorded", group, int(filed[:4]) // 10 * 10, value))
    return pd.DataFrame(out, columns=["trait", "line", "slug", "pool", "company", "maturity", "decade", "value"])


def decade_means(lines: pd.DataFrame) -> List[dict]:
    """Mean and 95% interval for each pool, maturity and decade; no mean under MIN_LINES lines."""
    from scipy.stats import t

    out = []
    for (pool, maturity, decade), of in lines.groupby(["pool", "maturity", "decade"]):
        values, n = of["value"].tolist(), len(of)
        enough = n >= MIN_LINES
        out.append({"pool": pool, "maturity": maturity, "decade": decade, "n": n,
                    "mean": mean(values) if enough else None,
                    "margin": float(t.ppf(0.975, n - 1)) * stdev(values) / n ** 0.5 if enough else None})
    return out


def trackable(lines: pd.DataFrame) -> List[str]:
    """Traits with an average in at least two decades for some pool and maturity group."""
    n = lines.groupby(["trait", "pool", "maturity", "decade"]).size()
    decades = (n >= MIN_LINES).groupby(["trait", "pool", "maturity"]).sum()
    enough = set(decades[decades >= 2].index.get_level_values("trait"))
    return [code for code in TRAITS if code in enough]
