from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from app import theme
from app.dbconn import require_conn
from cornpedia.analysis.adaptation import predict_rm_surface
from cornpedia.queries import get_inbred, inbred_catalog
from cornpedia.viz.map import county_choropleth

theme.apply("Map · Cornpedia")
conn = require_conn()
theme.kicker("rm zone  ·  i-35 trait gate")
st.title("RM-zone fitness — not yield")
st.caption(
    "This is not a G2F yield map and not a GEBV. County color is how well the "
    "hybrid CRM matches a latitude RM map of the Pioneer 12-state belt. "
    "West of I-35 is discounted when greensnap / Goss's wilt is poor; long ears "
    "(flex proxy) help. Hybrid CRM is the average of the parents plus the RM "
    "span of hybrids those lines actually made."
)

cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
if cat.empty:
    st.info("Catalog is empty.")
    st.stop()

qp = st.query_params.get("slug")
if isinstance(qp, list):
    qp = qp[0] if qp else None
qp_partner = st.query_params.get("partner")
if isinstance(qp_partner, list):
    qp_partner = qp_partner[0] if qp_partner else None
names = cat["display_name"].tolist()
default = 0
if qp:
    rec = get_inbred(conn, qp)
    if rec and rec["display_name"] in names:
        default = names.index(rec["display_name"])

c1, c2 = st.columns(2)
focal_name = c1.selectbox("Female / focal", names, index=min(default, len(names) - 1))
focal = cat.loc[cat["display_name"] == focal_name].iloc[0]
opp = "NSS" if focal.get("pool") == "SS" else "SS"
opp_names = cat.loc[cat["pool"] == opp, "display_name"].tolist() or names
p_default = 0
if qp_partner:
    prec = get_inbred(conn, qp_partner)
    if prec and prec["display_name"] in opp_names:
        p_default = opp_names.index(prec["display_name"])
    elif prec and prec["display_name"] in names:
        opp_names = names
        p_default = names.index(prec["display_name"])
partner_name = c2.selectbox("Male / partner", opp_names, index=min(p_default, max(len(opp_names) - 1, 0)))
partner = cat.loc[cat["display_name"] == partner_name].iloc[0]

pred, meta = predict_rm_surface(conn, int(focal["id"]), int(partner["id"]))
if pred.empty:
    st.warning("County shapefile missing — cannot paint the belt.")
    st.stop()

title = "{} × {} — RM-zone fitness (0–100)".format(focal_name, partner_name)
fig = county_choropleth(pred, title=title)
st.plotly_chart(fig, use_container_width=True)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Hybrid CRM", meta.get("hybrid_rm") or "—")
span = meta.get("rm_span") or (None, None)
m2.metric("Commercial RM span", "{}–{}".format(span[0], span[1]) if span[0] else "—")
m3.metric("West-of-I-35 penalty", "{:.0%}".format(meta.get("west_penalty") or 0))
m4.metric("Belt states", meta.get("n_states") or "—")
if meta.get("notes"):
    st.caption(" · ".join(meta["notes"]))
st.caption("Method: {}.".format(meta.get("method")))
theme.disclaimer()
