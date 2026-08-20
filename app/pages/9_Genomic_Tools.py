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
theme.kicker("founder-block overlap  ·  not a PHG")
st.title("Shared founder blocks")
st.caption(
    "This is not a Practical Haplotype Graph and there is no VCF in the repo. "
    "A “block” here is a public founder with ≥5% expected nuclear contribution "
    "on both lines — pedigree overlap, not a sequenced haplotype. "
    "Only G2F-genotyped (public panel) lines are listed. "
    "G2F plots are experimental context, not commercial hybrids."
)

panel = public_geno_ids(conn)
if panel.empty:
    st.info("No G2F-typed non-stub lines in the database.")
    st.stop()

enriched = enrich_catalog(conn, panel)
st.caption("{:,} public-geno lines".format(len(enriched)))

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
st.dataframe(foot[cols], use_container_width=True, hide_index=True, height=280)

names = panel["display_name"].tolist()
c1, c2 = st.columns(2)
a = c1.selectbox("Line A", names, index=names.index("B73") if "B73" in names else 0)
b = c2.selectbox("Line B", names, index=names.index("Mo17") if "Mo17" in names else min(1, len(names) - 1))

ids = panel["id"].tolist()
blocks = founder_blocks(conn, ids)
shared = shared_blocks(blocks, a, b)
st.subheader("Shared founder blocks · {} × {}".format(a, b))
if shared.empty:
    st.info("No shared founder ≥5% on both sides (or no founder path).")
else:
    st.dataframe(shared.rename(columns={
        "founder": "block", "founder_pool": "pool",
        "frac_a": a, "frac_b": b, "shared": "min share",
    }), use_container_width=True, hide_index=True)
    fig = px.bar(
        shared, x="shared", y="founder", orientation="h",
        title="Minimum shared founder fraction",
        color="founder_pool",
        color_discrete_map={"SS": "#C6F54A", "NSS": "#3EE0C5"},
    )
    fig.update_layout(height=320, yaxis_title="")
    st.plotly_chart(fig, use_container_width=True)

st.subheader("Founder-block matrix (top public-geno hubs)")
top_names = panel.head(18)["display_name"].tolist()
sub = blocks[blocks["line"].isin(top_names)]
mat = block_matrix(sub)
if not mat.empty:
    fig = px.imshow(
        mat, color_continuous_scale="YlGn", aspect="auto",
        title="Practical haplotype table — founder contribution",
    )
    fig.update_layout(height=480)
    st.plotly_chart(fig, use_container_width=True)

st.caption(
    "Years of commercial release = first and last disclosed hybrid issue/application year. "
    "A 5+ year span means the line stayed in hybrid production."
)
theme.disclaimer()
