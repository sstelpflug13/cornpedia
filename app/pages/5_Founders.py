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
from cornpedia.analysis.recommend import bottleneck
from app.dbconn import cached_catalog
from cornpedia.queries import founder_share, get_inbred, inbred_catalog

theme.apply("Founders · Cornpedia")
conn = require_conn()
theme.kicker("ancestry  ·  bottleneck")
st.title("Founder contribution & genetic bottleneck")
st.caption(
    "How much modern patented material still traces to B73, Mo17, and the other public classics. "
    "Opposite-pool admixture on each inbred is the expected fraction from the other heterotic pool "
    "(an NSS line with B14 blood is SS-admixed)."
)

bn = bottleneck(conn)
if bn.empty:
    st.info("Founder paths not reconstructed yet. Rebuild the database after pedigree parse.")
    st.stop()

fig = px.bar(
    bn.sort_values("n_descendants"),
    x="n_descendants", y="founder", orientation="h",
    color="frac_still_protected",
    color_continuous_scale="YlOrRd",
    title="Inbreds with ≥5% expected founder contribution",
    hover_data=["mean_contribution", "frac_still_protected"],
)
fig.update_layout(height=480, coloraxis_colorbar_title="still protected")
st.plotly_chart(fig, use_container_width=True)
st.dataframe(bn, use_container_width=True, hide_index=True)

theme.kicker("inspect a modern line")
cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
focus = st.selectbox("Inbred", cat["display_name"].tolist())
slug = cat.loc[cat["display_name"] == focus, "slug"].iloc[0]
rec = get_inbred(conn, slug)
fs = founder_share(conn, rec["id"], method="pedigree_path")
if fs.empty:
    st.caption("No founder path for this line.")
else:
    fig2 = px.pie(
        fs, names="founder", values="contribution", hole=0.55,
        title="{} founder mix".format(rec["display_name"]),
        color="founder",
        color_discrete_map=theme.FOUNDER_COLORS,
    )
    st.plotly_chart(fig2, use_container_width=True)
    st.dataframe(fs, use_container_width=True, hide_index=True)

theme.disclaimer()
