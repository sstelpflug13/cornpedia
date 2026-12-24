from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import cached_enriched_catalog, require_conn
from cornpedia.queries import coverage_stats, distinct_values, enrich_catalog, inbred_catalog

theme.apply("Catalog · Cornpedia")
conn = require_conn()
theme.kicker("catalog  ·  field corn")
st.title("Search the inbred graph")

q = st.text_input("Query", placeholder="B73, PHZ51, pedigree token, alias…")
c1, c2, c3, c4 = st.columns(4)
statuses = c1.multiselect(
    "Protection",
    ["on-patent", "on-pvp", "pending-pvp", "off-patent", "ex-pvp", "never-protected", "no-record"],
)
hets = c2.multiselect("Heterotic primary", distinct_values(conn, "heterotic_primary"))
pools = c3.multiselect("Pool (SS female / NSS male)", ["SS", "NSS", "mixed", "unknown"])
usable = c4.checkbox(
    "Protection ended", value=False,
    help="Off-patent, ex-PVP or never-protected, going by the records held here. "
    "Lines with no record are left out. Not legal advice: check the patent itself before use.",
)
g2f_only = c4.checkbox("G2F genotyped only", value=False)
hide = c4.checkbox("Hide pedigree stubs", value=True)
hide_ctx = c4.checkbox("Hide G2F-only experimental", value=True)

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
    "{:,} lines. Click a row, then Open. {} G2F tester crosses are never counted as commercial.".format(
        len(df), cov.get("note") or ""
    )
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
    "t_yield": "per se yld",
    "t_moisture": "per se mst",
    "t_test_weight": "per se TW",
    "t_plant_height": "per se PHt",
    "t_ear_height": "per se EHt",
    "t_ear_length": "per se ear cm",
    "t_stalk_lodging": "per se stk lg",
    "t_root_lodging": "per se rt lg",
    "t_brittle_snap": "per se snap",
    "t_green_snap": "per se grn snap",
    "t_kernel_rows": "per se KRN",
    "t_tassel_branches": "per se tassel",
    "t_internode_length": "per se intern.",
    "t_cob_diameter": "per se cob",
    "t_gdu_silk": "per se GDU silk",
    "t_gdu_pollen": "per se GDU pollen",
    "t_days_to_silk": "per se silk d",
    "t_days_to_pollen": "per se pollen d",
    "t_goss_wilt": "per se Goss",
    "t_yield_moisture": "per se yld/mst",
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
preferred = [
    "display_name", "protection_status", "pedigree_raw", "pool", "heterotic_primary", "company",
    "maturity_rm", "hybrid_rm_min", "hybrid_rm_max",
    "n_patented_progeny", "n_patented_hybrids", "n_commercial_hybrids", "n_hybrid_partners",
    "hybrid_year_min", "hybrid_year_max",
    "inventor",
    "t_yield", "t_moisture", "t_test_weight", "t_plant_height", "t_ear_height",
    "t_ear_length", "t_stalk_lodging", "t_root_lodging", "t_brittle_snap",
    "t_green_snap", "t_kernel_rows", "t_tassel_branches", "t_internode_length",
    "t_cob_diameter", "t_gdu_silk", "t_gdu_pollen", "t_days_to_silk",
    "t_days_to_pollen", "t_goss_wilt", "t_yield_moisture",
    "gca_yield", "gca_moisture", "gca_test_weight", "gca_plant_ht", "gca_ear_ht",
    "gca_stalk_lodging", "gca_root_lodging", "gca_green_snap",
    "g2f_yield", "g2f_moisture", "g2f_test_weight", "g2f_plant_ht", "g2f_ear_ht",
    "g2f_stalk_lodging", "g2f_root_lodging", "g2f_green_snap",
    "slug",
]
if df is None or df.empty:
    st.info("No lines match these filters.")
    st.stop()

have = [c for c in preferred if c in df.columns and (c == "slug" or df[c].notna().any())]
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
        **{c: st.column_config.NumberColumn(format="%.1f")
           for c in pretty.columns if c.startswith("per se ")},
    },
    on_select="rerun",
    selection_mode="single-row",
    key="catalog_table",
)
st.caption(
    "Read left → right: identity / company / RM / commercial footprint, then inventor, "
    "then inbred per se (patent + PVP), then hybrid GCA (G2F residual vs year×location "
    "mean), then G2F plot means. GCA and G2F are hybrid-as-parent values, not GEBVs. "
    "G2F plots are experimental context, not commercial hybrids."
)

rows = event.selection.rows if event is not None else []
if rows and int(rows[0]) < len(show):
    picked = show.iloc[int(rows[0])]
    if st.button("Open dossier · {}".format(picked["display_name"]), type="primary"):
        theme.open_inbred(picked["slug"])

st.download_button("Export this table (CSV)", pretty.to_csv(index=False), "cornpedia_catalog.csv", "text/csv")
