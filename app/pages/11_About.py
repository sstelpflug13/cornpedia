from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import require_conn
from cornpedia.config import DB_PATH
from cornpedia.queries import db_stats, hybrid_catalog, inbred_catalog
from cornpedia.status import today

theme.apply("About · Cornpedia")
conn = require_conn()
st.title("About Cornpedia")

stats = db_stats(conn)
m = st.columns(4)
for col, (label, key) in zip(m, (
    ("Inbreds and parents", "inbreds"), ("Commercial hybrids", "hybrids"),
    ("Patent and PVP records", "protection"), ("Trait values", "traits"),
)):
    col.metric(label, "{:,}".format(stats[key]))
st.caption("Records run to {}. Protection status is worked out for {}.".format(
    stats.get("as_of") or "an unknown date", today().isoformat()))

st.markdown("""
### What this is
Cornpedia is an open field-corn pedigree, patent, and PVP instrument. It is designed
as a more complete, inspectable alternative to closed commercial query systems.

### Scope
Field corn only. Sweet corn and popcorn are excluded.

### Sources
| Code | What | Notes |
|---|---|---|
| `seed_sheet` | User `Maize_PF.xlsx` | The maintainer's own flat file of inbreds, hybrids and synthetics |
| `ams_pvp` | USDA-AMS PVP Application Status Report | Field corn certificates, including 2026 issues |
| `uspto_fpo` | USPTO utility patents via FreePatentsOnline | Quantitative traits + claims parsed from full text |
| `public_founders` | Public founder catalog | B73, Mo17, Oh43… with literature / GRIN PIs |
| `uspto_recent` | Inbred patents granted since 2019 | Number, line, dates; parents only where published text gives them |
| `grin` / `maizegdb` | Public germplasm DBs | Wired as sources; live fetch may be blocked |

### Protection clock
Status is worked out for today from the records held here, which run to the date above. **on-patent** beats **on-pvp**.
A PVP application with no certificate yet is **pending-pvp**. Expired patents with no
live PVP are **off-patent**. Expired PVP without a patent history is **ex-pvp**. Public
lines with neither are **never-protected**. A company line with neither is **no-record**:
nothing is on file here, which does not mean that the line is free to use.

A patent above US 10,000,000 with no expiry on file counts as in force, because its
20-year term cannot have ended. These statuses are not legal advice.

### Measured traits
Trait values and disease ratings are read by program from patents and PVP certificates, then
checked with rules. Where one document gives several numbers for a trait, the one that repeats
is used, or the certificate's. If they still conflict, no value is shown.

### Expand the graph
1. Drop new rows into the seed workbook or AMS extract.
2. `python scripts/fetch_patents.py --limit 400` then rebuild.
3. `python -m cornpedia.ingest.build`
""")

st.subheader("Downloads")
edges = pd.read_sql_query(
    """SELECT c.display_name AS child, p.display_name AS parent, e.role, e.contribution
       FROM pedigree_edges e JOIN inbreds c ON c.id = e.child_id
       LEFT JOIN inbreds p ON p.id = e.parent_id""",
    conn,
)
d = st.columns(4)
for col, label, name, table in (
    (d[0], "Lines (CSV)", "cornpedia_inbreds.csv", inbred_catalog(conn)),
    (d[1], "Hybrids (CSV)", "cornpedia_hybrids.csv", hybrid_catalog(conn)),
    (d[2], "Parent links (CSV)", "cornpedia_pedigree_edges.csv", edges),
):
    col.download_button(label, table.to_csv(index=False), name, "text/csv", width="stretch")
# Read on the click. Kept in a visitor's session, the 50 MB would stay in memory for every visitor.
d[3].download_button(
    "The full database", DB_PATH.read_bytes, "cornpedia.sqlite", "application/vnd.sqlite3",
    width="stretch", on_click="ignore",
)

srcs = conn.execute("SELECT code, name, url, retrieved_at, notes FROM sources").fetchall()
st.subheader("Source registry")
theme.table(pd.DataFrame([dict(r) for r in srcs]).rename(columns={"name": "source"}))
theme.disclaimer()
