from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.queries import hybrid_catalog

theme.apply("Hybrids · Cornpedia")
conn = require_conn()
theme.kicker("hybrids  ·  patented combinations")
st.title("Patented hybrids")
st.caption("G2F tester crosses are excluded from this commercial list. Click a row, then open the hybrid or a parent.")

q = st.text_input("Search hybrid, parent, pedigree")
df = hybrid_catalog(conn, q=q)
st.caption("{:,} hybrids".format(len(df)))
if df.empty:
    st.info("No hybrids match.")
    st.stop()

show = df.reset_index(drop=True)
event = st.dataframe(
    show,
    use_container_width=True,
    hide_index=True,
    height=560,
    on_select="rerun",
    selection_mode="single-row",
    key="hybrids_table",
)
row = None
try:
    sel = event.selection.rows if event is not None else []
    if sel:
        row = show.iloc[int(sel[0])]
except Exception:
    row = None
if row is not None:
    c1, c2, c3 = st.columns(3)
    if row.get("slug") and c1.button("Open hybrid · {}".format(row["name"]), type="primary"):
        theme.open_hybrid(row["slug"])
    if row.get("female_slug") and c2.button("Female · {}".format(row.get("female_name") or "—")):
        theme.open_inbred(row["female_slug"])
    if row.get("male_slug") and c3.button("Male · {}".format(row.get("male_name") or "—")):
        theme.open_inbred(row["male_slug"])

st.download_button("Export hybrids CSV", df.to_csv(index=False), "cornpedia_hybrids.csv", "text/csv")
