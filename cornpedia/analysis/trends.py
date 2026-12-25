"""How a trait has changed in lines filed for protection, by pool, maturity and decade."""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from statistics import mean, median, stdev
from typing import Dict, List, Optional

import pandas as pd

from cornpedia.analysis.families import firm
from cornpedia.analysis.measured import DISEASE, EAR, PLANT, Measured

MATURITY = (("Early, 75 to 92 RM", 75, 92), ("Mid, 93 to 105 RM", 93, 105), ("Late, 106 to 120 RM", 106, 120))
TRAITS = {**EAR, **PLANT, **DISEASE}
UNPLACED = "No maturity on file"
# Seed companies under the owner they ended up with. Northrup King, Novartis and Sandoz lines are
# already filed under Syngenta here, and Funk was Ciba's seed company.
OWNERS = {
    "Bayer": ("DeKalb", "Monsanto", "Bayer", "Holden", "Holden's Foundation Seeds", "Asgrow"),
    "Syngenta": ("Syngenta", "Golden Harvest", "Garst", "Ciba", "Funk", "Northrup King", "Novartis", "Sandoz"),
}
_OWNER = {name: owner for owner, names in OWNERS.items() for name in names}
MIN_LINES = 5  # fewer lines than this and no average is given


def maturity_group(rm: Optional[float]) -> Optional[str]:
    if rm is None:
        return None
    return next((name for name, low, high in MATURITY if low <= round(rm) <= high), None)


def owner(origin: Optional[str]) -> str:
    name = firm(origin)
    return _OWNER.get(name, name) or "Not recorded"


def hybrid_maturity(conn: sqlite3.Connection) -> Dict[int, float]:
    """The middle maturity of each line's hybrids.

    Where a line has its own maturity too, the two put it in the same group nine times in ten.
    """
    found = defaultdict(list)
    for female, male, text in conn.execute("SELECT female_id, male_id, maturity_raw FROM hybrids"):
        number = re.search(r"\d{2,3}(?:\.\d)?", str(text or ""))
        if number and 65 <= float(number.group()) <= 135:
            for parent in {female, male} - {None}:
                found[parent].append(float(number.group()))
    return {i: median(values) for i, values in found.items()}


def trait_lines(conn: sqlite3.Connection, measured: Measured) -> pd.DataFrame:
    """One row per line and trait, for lines with a pool and a filing date.

    ``maturity`` is the line's own group, else its hybrids', else UNPLACED.
    """
    rows = conn.execute(
        """SELECT i.id, i.display_name, i.slug, i.pool, i.germplasm_origin, i.maturity_rm,
                  MIN(COALESCE(NULLIF(p.application_date,''), NULLIF(p.issue_date,''), NULLIF(p.certification_date,'')))
           FROM inbreds i JOIN protection p ON p.inbred_id=i.id
           WHERE i.pool IN ('SS','NSS') AND i.is_stub=0 AND IFNULL(i.g2f_context, 0)=0 GROUP BY i.id""").fetchall()
    from_hybrids = hybrid_maturity(conn)
    out = []
    for iid, name, slug, pool, origin, rm, filed in rows:
        if not filed:
            continue
        group = maturity_group(rm or from_hybrids.get(iid)) or UNPLACED
        for code in TRAITS:
            value = measured.values.get(("line", code), {}).get(iid)
            if value is not None:
                out.append((code, name, slug, pool, owner(origin), group, int(filed[:4]) // 10 * 10, value))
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
