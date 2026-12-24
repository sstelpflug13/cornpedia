from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.queries import db_stats

theme.apply("About · Cornpedia")
conn = require_conn()
c_mark, c_title = st.columns([0.16, 0.84], vertical_alignment="center")
with c_mark:
    if theme.MARK_PATH.exists():
        st.image(str(theme.MARK_PATH), width=96)
with c_title:
    theme.kicker("provenance  ·  methods  ·  limits")
    st.title("About Cornpedia")

stats = db_stats(conn)
m = st.columns(4)
for col, (label, key) in zip(m, (
    ("Inbreds and parents", "inbreds"), ("Commercial hybrids", "hybrids"),
    ("Patent and PVP records", "protection"), ("Trait values", "traits"),
)):
    col.metric(label, "{:,}".format(stats[key]))
st.caption("Protection status is worked out for {}.".format(stats.get("as_of") or "an unknown date"))

st.markdown("""
### What this is
Cornpedia is an open field-corn pedigree, patent, and PVP instrument. It is designed
as a more complete, inspectable alternative to closed commercial query systems.

### Scope
Field corn only. Sweet corn and popcorn are excluded.

### Sources
| Code | What | Notes |
|---|---|---|
| `seed_sheet` | User `Maize_PF.xlsx` | CPIS-style inbred + hybrid + synthetic extract |
| `ams_pvp` | USDA-AMS PVP Application Status Report | Field corn certificates, including 2026 issues |
| `uspto_fpo` | USPTO utility patents via FreePatentsOnline | Quantitative traits + claims parsed from full text |
| `public_founders` | Public founder catalog | B73, Mo17, Oh43… with literature / GRIN PIs |
| `cpis_public` | cornpatentinfo.com public pages | Definitions only — paywalled search is **not** scraped |
| `uspto_recent` | Inbred patents granted since 2019 | Number, line, dates; parents only where published text gives them |
| `grin` / `maizegdb` | Public germplasm DBs | Wired as sources; live fetch may be blocked |

### Protection clock
Status is computed as of the `as_of` date in `meta`. **on-patent** beats **on-pvp**.
A PVP application with no certificate yet is **pending-pvp**. Expired patents with no
live PVP are **off-patent**. Expired PVP without a patent history is **ex-pvp**. Public
lines with neither are **never-protected**. A company line with neither is **no-record**:
nothing is on file here, which does not mean that the line is free to use.

A patent above US 10,000,000 with no expiry on file counts as in force, because its
20-year term cannot have ended. These statuses are not legal advice.

### Predictions
The county map and the pair scores are **illustrative**. They use pedigrees, maturity,
patented hybrids and heterotic group, not marker data. They are not recommendations.

### Expand the graph
1. Drop new rows into the seed workbook or AMS extract.
2. `python scripts/fetch_patents.py --limit 400` then rebuild.
3. `python -m cornpedia.ingest.build`
""")

srcs = conn.execute("SELECT code, name, url, retrieved_at, notes FROM sources").fetchall()
st.subheader("Source registry")
theme.table(pd.DataFrame([dict(r) for r in srcs]).rename(columns={"name": "source"}))
theme.disclaimer()
