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
from app.dbconn import cached_enriched_catalog, require_conn
from cornpedia.analysis.measured import DISEASE, EAR, FLOWERING, HYBRID, PLANT, SHAPE
from cornpedia.queries import coverage_stats, distinct_values, enrich_catalog, inbred_catalog

theme.apply("All lines · Cornpedia")
conn = require_conn()
st.title("All lines")

RATING_OR_TRAIT = {
    "rm": "Relative maturity, days",
    **{"t_" + code: trait.name + (", {}".format(trait.unit) if trait.unit else "")
       for table in (PLANT, FLOWERING, EAR, SHAPE) for code, trait in table.items()},
    **{"t_" + code: trait.name + ", of 9" for code, trait in DISEASE.items()},
    **{"h_" + code: "{} in test hybrids, {}".format(trait.name, trait.unit) for code, trait in HYBRID.items()},
}


def filters_from_link() -> None:
    """The home page links here with ?free=1&trait=key:low:high. Read it once per link."""
    asked = (st.query_params.get("free"), tuple(st.query_params.get_all("trait")))
    if asked == (None, ()) or st.session_state.get("filters_link") == asked:
        return
    st.session_state["filters_link"] = asked
    st.session_state["protection_ended"] = asked[0] == "1"
    traits = {}
    for part in asked[1]:
        key, low, high = (part.split(":") + ["", ""])[:3]
        if key not in RATING_OR_TRAIT:
            continue
        try:
            traits[key] = (float(low) if low else None, float(high) if high else None)
        except ValueError:
            continue
    st.session_state["trait_filters"] = list(traits)
    for key, (low, high) in traits.items():
        st.session_state["low_" + key], st.session_state["high_" + key] = low, high


filters_from_link()

q = st.text_input("Search by name, other name, pedigree, accession number or inventor", placeholder="B73, PHZ51, P3737…")
c1, c2, c3, c4 = st.columns(4)
statuses = c1.multiselect(
    "Protection",
    ["on-patent", "on-pvp", "pending-pvp", "off-patent", "ex-pvp", "never-protected", "no-record"],
)
hets = c2.multiselect("Heterotic group", distinct_values(conn, "heterotic_primary"))
pools = c3.multiselect("Side", ["SS", "NSS", "mixed", "unknown"])
usable = c4.checkbox(
    "Protection ended", key="protection_ended",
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
        for col in ("display_name", "slug", "other_id", "aliases", "pedigree_raw", "accession", "inventors"):
            mask = mask | df[col].astype(object).fillna("").str.lower().str.contains(like, regex=False)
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

asked = st.multiselect(
    "Measured traits", list(RATING_OR_TRAIT), format_func=RATING_OR_TRAIT.get,
    key="trait_filters", placeholder="Add a trait, such as relative maturity or Goss's wilt",
)
if asked and not df.empty:
    considered = len(df)
    columns = st.columns(3)
    missing = []
    for k, key in enumerate(asked):
        values = pd.to_numeric(df[key], errors="coerce") if key in df else pd.Series(float("nan"), df.index)
        missing.append("{:,} have nothing recorded for {}".format(int(values.isna().sum()), RATING_OR_TRAIT[key].split(",")[0]))
        with columns[k % 3]:
            st.markdown(RATING_OR_TRAIT[key])
            a, b = st.columns(2)
            low = a.number_input("From", value=None, key="low_" + key, placeholder="Any", format="%g")
            high = b.number_input("To", value=None, key="high_" + key, placeholder="Any", format="%g")
        keep = values.notna()
        if low is not None:
            keep &= values >= low
        if high is not None:
            keep &= values <= high
        df = df[keep.reindex(df.index)]
    st.caption("Lines with nothing recorded are left out. Of {:,} lines, {}.".format(
        considered, missing[0]) + "".join(" Of those left, {}.".format(m) for m in missing[1:]))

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
    "rm": "RM",
    "rm_basis": "RM from",
    "hybrid_rm_min": "hyb RM min",
    "hybrid_rm_max": "hyb RM max",
    "n_patented_progeny": "pat. progeny",
    "n_patented_hybrids": "pat. hybrids",
    "n_commercial_hybrids": "all hybrids",
    "n_hybrid_partners": "partners",
    "hybrid_year_min": "1st hybrid yr",
    "hybrid_year_max": "last hybrid yr",
    "accession": "accession no.",
    "patent_issued": "patent issued",
    "patent_expires": "patent expires",
    "inventors": "inventors",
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
for prefix, tables in (("t_", (PLANT, FLOWERING, EAR, SHAPE, DISEASE)), ("h_", (HYBRID,))):
    for table in tables:
        for code, trait in table.items():
            rename[prefix + code] = trait.name + (" in hybrids" if prefix == "h_" else "")

preferred = [
    "display_name", "protection_status", "pedigree_raw", "pool", "heterotic_primary", "company",
    "rm", "rm_basis", "accession", "patent_issued", "patent_expires", "inventors", "hybrid_rm_min", "hybrid_rm_max",
    "n_patented_progeny", "n_patented_hybrids", "n_commercial_hybrids", "n_hybrid_partners",
    "hybrid_year_min", "hybrid_year_max",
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
core = [*preferred[:4], *(c for c in asked if c != "rm"), *preferred[4:preferred.index("hybrid_year_max") + 1], "slug"]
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
st.caption("“RM from” says whether a relative maturity is printed or estimated from the line's hybrids or parents. "
           "A line with several patents shows the first issue date, the last end date and every accession number and inventor.")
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
