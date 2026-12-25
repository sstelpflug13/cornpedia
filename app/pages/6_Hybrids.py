from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.hybrid_trials import choices, on_file, ranking
from cornpedia.ingest.trial_rows import TRAITS
from cornpedia.product_names import decode, source_link
from cornpedia.queries import hybrid_catalog

theme.apply("Hybrids · Cornpedia")
conn = require_conn()
st.title("Hybrids")

VIEWS = ("All hybrids", "Ranked by patent trials")
if on_file(conn) and st.segmented_control("Show", VIEWS, default=VIEWS[0], label_visibility="collapsed") == VIEWS[1]:
    traits = choices(conn)
    c1, c2 = st.columns(2)
    company = c1.selectbox("Company", list(traits))
    trait = c2.selectbox("Trait", traits[company], format_func=lambda t: TRAITS[t][0])
    ranked = ranking(conn, company, trait)
    name, unit, _ = TRAITS[trait]
    st.caption("{:,} {} hybrids that shared check hybrids connect, though most never met in one trial. The estimate comes from every "
               "comparison a hybrid is in; with few comparisons it is pulled towards the average. Two hybrids closer than about "
               "three times the ± are not clearly different, and hybrids of like moisture or maturity compare best, because each was "
               "tested where it fits. Companies cannot be ranked against each other this way.".format(
                   len(ranked), company))
    picked = theme.table(
        ranked.rename(columns={"estimate": "{} ({})".format(name, unit), "error": "±", "moisture": "Moisture (%)"}),
        height=560, on_select="rerun", selection_mode="single-row", key="ranked_table")
    if picked.selection.rows:
        one = ranked.iloc[picked.selection.rows[0]]
        if one["slug"] and st.button("Open {}".format(one["hybrid"]), type="primary"):
            theme.open_hybrid(one["slug"])
        if one["line_slug"] and st.button("Open {}".format(one["hybrid"][12:].split(" ")[0]), type="primary"):
            theme.open_inbred(one["line_slug"])
    if ranked["line_slug"].notna().any():
        st.caption("\"Hybrid with PH123\" is a cross that the patent of that line tested without naming its other parent; "
                   "(2) marks a second one.")
    st.download_button("Download this ranking (CSV)", ranked.drop(columns=["slug", "line_slug"]).to_csv(index=False),
                       "cornpedia_{}_{}.csv".format(company.lower(), trait), "text/csv")
    st.stop()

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
