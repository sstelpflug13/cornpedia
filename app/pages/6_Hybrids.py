from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import require_conn
from cornpedia.product_names import decode, source_link
from cornpedia.queries import hybrid_catalog

theme.apply("Hybrids · Cornpedia")
conn = require_conn()
st.title("Hybrids")

q = st.text_input("Search by product name (P1197), hybrid, parent or pedigree")
df = hybrid_catalog(conn, q=q)
how, records = decode(q)
if how == "other version":
    st.info("{} is not on the public lists, but these versions of it are. Trait versions usually share one hybrid, "
            "though some do not, so check before relying on it.".format(q.strip().upper()))
for product, code, hybrid in sorted({(r["product"], r["code"], r["hybrid"]) for r in records}):
    links = ", ".join("[{}]({})".format(*source_link(r)) for r in records
                      if (r["product"], r["code"]) == (product, code))
    st.markdown("**{}** is {} ({}){}".format(
        product, code, links, "" if hybrid else ". No US hybrid patent on file here has that code."))
n_pat = int((df["patent_no"].fillna("") != "").sum()) if not df.empty else 0
st.caption("{:,} commercial hybrids, {:,} with a patent number. Select a row to open the hybrid or a parent. "
           "Test crosses from the G2F trials are left out.".format(len(df), n_pat))
if df.empty:
    st.info("No hybrids match.")
    st.stop()

show = df.reset_index(drop=True)
event = theme.table(
    show,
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
    if row.get("slug") and c1.button("Open {}".format(row["name"]), type="primary"):
        theme.open_hybrid(row["slug"])
    if row.get("female_slug") and c2.button("Open female {}".format(row.get("female_name") or "—")):
        theme.open_inbred(row["female_slug"])
    if row.get("male_slug") and c3.button("Open male {}".format(row.get("male_name") or "—")):
        theme.open_inbred(row["male_slug"])

st.download_button("Download this table (CSV)", df.to_csv(index=False), "cornpedia_hybrids.csv", "text/csv")
