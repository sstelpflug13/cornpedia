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

used = bn[bn["n_descendants"] > 0].sort_values("n_descendants")
fig = px.bar(
    used, x="n_descendants", y="founder", orientation="h",
    color="frac_still_protected", range_color=[0, 1],
    color_continuous_scale=theme.SEQUENTIAL,
    title="Lines expected to carry at least 5% of each founder",
    hover_data={"mean_contribution": ":.0%", "frac_still_protected": ":.0%"},
    labels=theme.LABELS,
)
fig.update_layout(
    height=110 + 20 * len(used), yaxis=dict(title="", dtick=1), xaxis_title="lines",
    coloraxis_colorbar=dict(title="still<br>protected", tickformat=".0%"),
)
theme.chart(fig)
theme.table(bn)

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
    # The bar always spans the whole genome, so an unknown part stays visible.
    st.markdown(theme.founder_bar(fs.to_dict("records")), unsafe_allow_html=True)
    known = float(fs["contribution"].sum())
    if known < 0.98:
        st.caption(
            "{:.0%} of {} traces to a listed founder. The rest runs into parents whose "
            "own pedigree is not public.".format(known, rec["display_name"])
        )
    theme.table(fs)

theme.disclaimer()
