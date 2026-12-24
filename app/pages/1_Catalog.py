from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import cached_enriched_catalog, require_conn
from cornpedia.analysis.measured import DISEASE, EAR, HYBRID, PLANT
from cornpedia.queries import coverage_stats, distinct_values, enrich_catalog, inbred_catalog

theme.apply("All lines · Cornpedia")
conn = require_conn()
st.title("All lines")

q = st.text_input("Search by name, other name or pedigree", placeholder="B73, PHZ51, P3737…")
c1, c2, c3, c4 = st.columns(4)
statuses = c1.multiselect(
    "Protection",
    ["on-patent", "on-pvp", "pending-pvp", "off-patent", "ex-pvp", "never-protected", "no-record"],
)
hets = c2.multiselect("Heterotic group", distinct_values(conn, "heterotic_primary"))
pools = c3.multiselect("Side", ["SS", "NSS", "mixed", "unknown"])
usable = c4.checkbox(
    "Protection ended", value=False,
    help="Off-patent, ex-PVP or never-protected, going by the records held here. "
    "Lines with no record are left out. Not legal advice: check the patent itself before use.",
)
g2f_only = c4.checkbox("Genotyped by G2F only", value=False)
hide = c4.checkbox("Hide lines known only as a parent", value=True)
hide_ctx = c4.checkbox("Hide lines seen only in G2F trials", value=True)

default_path = hide and hide_ctx
if default_path:
    df = cached_enriched_catalog()
    if df is None:
        df = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
        df = enrich_catalog(conn, df)
    else:
        df = df.copy()
    if q:
        like = q.strip().lower()
        mask = False
        for col in ("display_name", "slug", "other_id", "aliases", "pedigree_raw"):
            mask = mask | df[col].fillna("").str.lower().str.contains(like, regex=False)
        df = df[mask]
    if statuses:
        df = df[df["protection_status"].isin(statuses)]
    if hets:
        df = df[df["heterotic_primary"].isin(hets)]
    if pools:
        df = df[df["pool"].isin(pools)]
    if g2f_only and "g2f_typed" in df.columns:
        df = df[df["g2f_typed"] == 1]
else:
    df = inbred_catalog(
        conn, q=q, statuses=statuses or None, hets=hets or None,
        pools=pools or None, g2f_only=g2f_only, hide_stubs=hide,
        hide_g2f_context=hide_ctx,
    )
    if not df.empty:
        df = enrich_catalog(conn, df)

if usable and not df.empty:
    allow = {"off-patent", "ex-pvp", "never-protected"}
    if statuses:
        allow &= set(statuses)
    df = df[df["protection_status"].isin(allow)]

cov = coverage_stats(conn)
st.caption(
    "{:,} lines. Select a row to open its record. {}".format(len(df), cov.get("note") or "")
)

rename = {
    "display_name": "inbred",
    "pedigree_raw": "pedigree",
    "pool": "pool",
    "heterotic_primary": "group",
    "company": "company",
    "maturity_rm": "RM",
    "hybrid_rm_min": "hyb RM min",
    "hybrid_rm_max": "hyb RM max",
    "n_patented_progeny": "pat. progeny",
    "n_patented_hybrids": "pat. hybrids",
    "n_commercial_hybrids": "hybrids",
    "n_hybrid_partners": "partners",
    "hybrid_year_min": "1st hybrid yr",
    "hybrid_year_max": "last hybrid yr",
    "inventor": "inventor",
    "protection_status": "status",
    "gca_yield": "GCA yld",
    "gca_moisture": "GCA mst",
    "gca_test_weight": "GCA TW",
    "gca_plant_ht": "GCA PHt",
    "gca_ear_ht": "GCA EHt",
    "gca_stalk_lodging": "GCA stk lg",
    "gca_root_lodging": "GCA rt lg",
    "gca_green_snap": "GCA snap",
    "g2f_yield": "G2F yld",
    "g2f_moisture": "G2F mst",
    "g2f_test_weight": "G2F TW",
    "g2f_plant_ht": "G2F PHt",
    "g2f_ear_ht": "G2F EHt",
    "g2f_stalk_lodging": "G2F stk lg",
    "g2f_root_lodging": "G2F rt lg",
    "g2f_green_snap": "G2F snap",
}
for prefix, tables in (("t_", (PLANT, EAR, DISEASE)), ("h_", (HYBRID,))):
    for table in tables:
        for code, trait in table.items():
            rename[prefix + code] = trait.name + (" in hybrids" if prefix == "h_" else "")

preferred = [
    "display_name", "protection_status", "pedigree_raw", "pool", "heterotic_primary", "company",
    "maturity_rm", "hybrid_rm_min", "hybrid_rm_max",
    "n_patented_progeny", "n_patented_hybrids", "n_commercial_hybrids", "n_hybrid_partners",
    "hybrid_year_min", "hybrid_year_max",
    "inventor",
    *(c for c in rename if c[:2] in ("t_", "h_")),
    "gca_yield", "gca_moisture", "gca_test_weight", "gca_plant_ht", "gca_ear_ht",
    "gca_stalk_lodging", "gca_root_lodging", "gca_green_snap",
    "g2f_yield", "g2f_moisture", "g2f_test_weight", "g2f_plant_ht", "g2f_ear_ht",
    "g2f_stalk_lodging", "g2f_root_lodging", "g2f_green_snap",
    "slug",
]
if df is None or df.empty:
    st.info("No lines match these filters.")
    st.stop()

every = st.toggle("Show trait and trial columns", value=False)
core = preferred[:preferred.index("inventor")] + ["slug"]
have = [c for c in (preferred if every else core) if c in df.columns and (c == "slug" or df[c].notna().any())]
show = df[have].reset_index(drop=True)
pretty = show.rename(columns={k: rename[k] for k in have if k in rename})
event = st.dataframe(
    pretty,
    width="stretch",
    hide_index=True,
    height=540,
    column_config={
        "inbred": st.column_config.Column(pinned=True),
        "slug": None,
        **{c: st.column_config.NumberColumn(format="%d")
           for c in ("RM", "hyb RM min", "hyb RM max", "1st hybrid yr", "last hybrid yr")},
    },
    on_select="rerun",
    selection_mode="single-row",
    key="catalog_table",
)
if every:
    st.caption(
        "Trait columns come from each line's patent or certificate; ratings run to 9, most resistant. GCA and G2F columns "
        "are the average of its test hybrids in public G2F trials, not genomic predictions."
    )

rows = event.selection.rows if event is not None else []
if rows and int(rows[0]) < len(show):
    picked = show.iloc[int(rows[0])]
    if st.button("Open {}".format(picked["display_name"]), type="primary"):
        theme.open_inbred(picked["slug"])

st.download_button("Download this table (CSV)", pretty.to_csv(index=False), "cornpedia_catalog.csv", "text/csv")
