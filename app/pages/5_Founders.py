from __future__ import annotations

import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import require_conn
from cornpedia.analysis.recommend import bottleneck
from app.dbconn import cached_catalog
from cornpedia.viz import colours
from cornpedia.queries import founder_share, get_inbred, inbred_catalog

theme.apply("Founders · Cornpedia")
conn = require_conn()
st.title("Founders")
st.caption(
    "How many lines still trace to each founder, going by published pedigrees."
)

bn = bottleneck(conn)
if bn.empty:
    st.info("Founder paths not reconstructed yet. Rebuild the database after pedigree parse.")
    st.stop()

bn["group"] = [colours.founder_group(p, h) for p, h in zip(bn["pool"], bn["heterotic_primary"])]
bn["company"] = [colours.parent_company(o) for o in bn["germplasm_origin"]]
VIEWS = {"Heterotic group": ("group", colours.FOUNDER_GROUP_COLOUR), "Company": ("company", colours.COMPANY_COLOUR)}
view = st.segmented_control("Color founders by", list(VIEWS), default="Heterotic group") or "Heterotic group"
column, palette = VIEWS[view]
used = bn[bn["n_descendants"] > 0].sort_values("n_descendants")
fig = px.bar(
    used, x="n_descendants", y="founder", orientation="h",
    color=column, color_discrete_map=palette, category_orders={column: list(palette)},
    hover_data={"group": True, "company": True, "mean_contribution": ":.0%", "frac_still_protected": ":.0%"},
    labels=theme.LABELS,
)
fig.update_layout(
    height=110 + 20 * len(used), xaxis_title="lines",
    yaxis=dict(title="", dtick=1, categoryorder="array", categoryarray=used["founder"].tolist()),
    legend=dict(title="", orientation="h", x=0, y=1, yanchor="bottom"), margin_t=10,
)
st.markdown("**Lines expected to carry at least 5% of each founder**")
theme.chart(fig)
theme.table(bn, columns=["founder", "group", "company", "n_descendants", "mean_contribution", "frac_still_protected"])

st.subheader("Founders behind one line")
cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
focus = st.selectbox("Line", cat["display_name"].tolist())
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
