from __future__ import annotations

import sys
from pathlib import Path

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
st.write(stats)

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
| `grin` / `maizegdb` | Public germplasm DBs | Wired as sources; live fetch may be blocked |

### Protection clock
Status is computed as of the `as_of` date in `meta`. **on-patent** beats **on-pvp**.
Expired patents with no live PVP are **off-patent**. Expired PVP without a patent
history is **ex-pvp**. Founders with neither are **never-protected**.

### Predictions
G×E county surfaces and PHG-style complementarity are **illustrative**. They mix
historical hybrid success, heterotic opposition, and a demo haplotype layer.
They are not official recommendations.

### Expand the graph
1. Drop new rows into the seed workbook or AMS extract.
2. `python scripts/fetch_patents.py --limit 400` then rebuild.
3. `python -m cornpedia.ingest.build`
4. Upload private genotypes on **Genomic tools** (data stays local).
""")

srcs = conn.execute("SELECT code, name, url, retrieved_at, notes FROM sources").fetchall()
st.subheader("Source registry")
import pandas as pd
st.dataframe(pd.DataFrame([dict(r) for r in srcs]), use_container_width=True, hide_index=True)
theme.disclaimer()
