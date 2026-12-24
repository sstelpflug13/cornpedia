from __future__ import annotations

import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.analysis.phg import block_matrix, founder_blocks, public_geno_ids, shared_blocks
from cornpedia.queries import enrich_catalog

theme.apply("Genomics · Cornpedia")
conn = require_conn()
theme.kicker("expected founder shares  ·  from pedigrees, not markers")
st.title("Shared founders")
st.caption(
    "Two lines share a founder when each is expected, from its pedigree, to carry at least 5% "
    "of it. No marker data is used, so this does not show which segments they share. "
    "Only commercial lines that were genotyped by G2F are listed."
)

panel = public_geno_ids(conn)
if panel.empty:
    st.info("No G2F-typed non-stub lines in the database.")
    st.stop()

enriched = enrich_catalog(conn, panel)
st.caption("{:,} genotyped lines".format(len(enriched)))

foot = enriched.rename(columns={
    "display_name": "inbred",
    "pedigree_raw": "pedigree",
    "heterotic_primary": "group",
    "hybrid_rm_min": "hyb RM min",
    "hybrid_rm_max": "hyb RM max",
    "hybrid_year_min": "1st hybrid yr",
    "hybrid_year_max": "last hybrid yr",
    "n_commercial_hybrids": "hybrids",
    "n_patented_progeny": "pat. progeny",
})
cols = [c for c in (
    "inbred", "pedigree", "pool", "group", "hyb RM min", "hyb RM max",
    "1st hybrid yr", "last hybrid yr", "hybrids", "pat. progeny",
) if c in foot.columns]
st.dataframe(foot[cols], width="stretch", hide_index=True, height=280)

names = panel["display_name"].tolist()
c1, c2 = st.columns(2)
a = c1.selectbox("Line A", names, index=names.index("B73") if "B73" in names else 0)
b = c2.selectbox("Line B", names, index=names.index("Mo17") if "Mo17" in names else min(1, len(names) - 1))

if a == b:
    st.info("Pick two different lines.")
    st.stop()

ids = panel["id"].tolist()
blocks = founder_blocks(conn, ids)
shared = shared_blocks(blocks, a, b)
st.subheader("Founders shared by {} and {}".format(a, b))
if shared.empty:
    st.info("No shared founder ≥5% on both sides (or no founder path).")
else:
    long = shared.melt(
        id_vars=["founder"], value_vars=["frac_a", "frac_b"], var_name="line", value_name="share"
    )
    long["line"] = long["line"].map({"frac_a": a, "frac_b": b})
    fig = px.bar(
        long, x="share", y="founder", color="line", orientation="h", barmode="group",
        title="Expected share of each founder", color_discrete_sequence=["#C6F54A", "#3EE0C5"],
    )
    fig.update_layout(
        height=150 + 46 * len(shared), xaxis=dict(title="", tickformat=".0%", rangemode="tozero"),
        yaxis=dict(title="", categoryorder="total ascending"), legend_title="",
    )
    theme.chart(fig)

st.subheader("Founder shares of the most-used genotyped lines")
top_names = panel.head(18)["display_name"].tolist()
sub = blocks[blocks["line"].isin(top_names)]
mat = block_matrix(sub)
if not mat.empty:
    fig = px.imshow(
        mat, color_continuous_scale=theme.SEQUENTIAL, aspect="auto", zmin=0,
        labels=dict(x="founder", y="", color="share"),
    )
    fig.update_layout(height=130 + 24 * len(mat), yaxis=dict(dtick=1), xaxis=dict(dtick=1),
                      coloraxis_colorbar_tickformat=".0%")
    theme.chart(fig)

st.caption(
    "First and last hybrid year are the issue (or filing) years of the hybrids on file."
)
theme.disclaimer()
