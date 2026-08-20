from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from app.dbconn import cached_catalog
from cornpedia.queries import founder_share, get_inbred, inbred_catalog, traits_for

theme.apply("Compare · Cornpedia")
conn = require_conn()
theme.kicker("differential  ·  2–4 inbreds")
st.title("Side-by-side comparison")

cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
options = cat["display_name"].tolist()
picks = st.multiselect("Select 2–4 inbreds", options, default=[n for n in ("B73", "Mo17") if n in options][:2])
if len(picks) < 2:
    st.info("Pick at least two lines.")
    st.stop()
if len(picks) > 4:
    picks = picks[:4]
    st.warning("Capped at 4.")

recs = []
for name in picks:
    slug = cat.loc[cat["display_name"] == name, "slug"].iloc[0]
    recs.append(get_inbred(conn, slug))

cols = st.columns(len(recs))
keys = [
    ("protection_status", "status"),
    ("heterotic_group", "heterotic"),
    ("germplasm_origin", "origin"),
    ("pedigree_raw", "pedigree"),
    ("maturity_rm", "RM"),
    ("usage", "usage"),
    ("n_patented_progeny", "patented progeny"),
    ("n_patented_descendants", "patented descendants"),
    ("n_commercial_hybrids", "hybrids"),
    ("n_hybrid_partners", "partners"),
    ("completeness", "data density"),
]
for col, rec in zip(cols, recs):
    with col:
        st.markdown("<h3>{}</h3>{}".format(rec["display_name"], theme.badge(rec["protection_status"])),
                    unsafe_allow_html=True)
        for k, label in keys:
            val = rec.get(k)
            if k == "completeness" and val is not None:
                val = "{:.0%}".format(val)
            st.markdown("**{}**  \n{}".format(label, val if val not in (None, "") else "—"))

# shared ancestry via founders
st.subheader("Shared founder ancestry")
frames = []
for rec in recs:
    fs = founder_share(conn, rec["id"])
    if fs.empty:
        continue
    tmp = fs[["founder", "contribution"]].copy()
    tmp["inbred"] = rec["display_name"]
    frames.append(tmp)
if frames:
    long = pd.concat(frames, ignore_index=True)
    fig = px.bar(long, x="founder", y="contribution", color="inbred", barmode="group",
                 title="Founder contribution overlap")
    st.plotly_chart(fig, use_container_width=True)
else:
    st.caption("No reconstructed founder paths for this set.")

st.subheader("Trait overlay")
tframes = []
for rec in recs:
    tr = traits_for(conn, rec["id"])
    if tr.empty:
        continue
    tr = tr.copy()
    tr["inbred"] = rec["display_name"]
    tframes.append(tr)
if tframes:
    tlong = pd.concat(tframes, ignore_index=True)
    num = tlong.dropna(subset=["value_num"])
    if not num.empty:
        fig = px.bar(num, x="trait_name", y="value_num", color="inbred", barmode="group")
        fig.update_layout(xaxis_title="", yaxis_title="")
        st.plotly_chart(fig, use_container_width=True)
    st.dataframe(tlong[["inbred", "trait_name", "value_num", "unit", "source_kind", "source_ref"]],
                 use_container_width=True, hide_index=True)
else:
    st.caption("No extracted traits for this set yet.")

# haplotype proxy: complementary if different heterotic + low shared founders
st.subheader("Complementarity proxy")
if len(recs) == 2:
    a, b = recs
    same_het = (a.get("heterotic_primary") or "") == (b.get("heterotic_primary") or "") and a.get("heterotic_primary")
    fa = set(founder_share(conn, a["id"])["founder"]) if not founder_share(conn, a["id"]).empty else set()
    fb = set(founder_share(conn, b["id"])["founder"]) if not founder_share(conn, b["id"]).empty else set()
    shared = fa & fb
    score = 0.7 if not same_het else 0.3
    if shared:
        score -= 0.08 * len(shared)
    score = max(0.1, min(0.95, score))
    level = "high" if score >= 0.6 else "medium" if score >= 0.4 else "low"
    st.markdown(
        "Heterotic split: **{} × {}**. Shared founders: {}. Proxy score **{:.2f}** {}".format(
            a.get("heterotic_primary") or "—", b.get("heterotic_primary") or "—",
            ", ".join(sorted(shared)) or "none reconstructed",
            score, theme.conf_badge(level),
        ),
        unsafe_allow_html=True,
    )

theme.disclaimer()
