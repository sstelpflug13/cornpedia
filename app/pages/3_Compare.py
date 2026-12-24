from __future__ import annotations

import html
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
from cornpedia.analysis.recommend import score_pair
from cornpedia.queries import founder_share, get_inbred, inbred_catalog, traits_for

theme.apply("Compare · Cornpedia")
conn = require_conn()
theme.kicker("differential  ·  2–4 inbreds")
st.title("Side-by-side comparison")

cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
options = cat["display_name"].tolist()
picks = st.multiselect("Select 2–4 inbreds", options, max_selections=4, default=[n for n in ("B73", "Mo17") if n in options][:2])
if len(picks) < 2:
    st.info("Pick at least two lines.")
    st.stop()

LINE_COLORS = ["#C6F54A", "#3EE0C5", "#F5C14A", "#A78BFA"]
recs = []
for name in picks:
    slug = cat.loc[cat["display_name"] == name, "slug"].iloc[0]
    recs.append(get_inbred(conn, slug))

keys = [
    ("pool", "pool"),
    ("heterotic_group", "heterotic group"),
    ("germplasm_origin", "origin"),
    ("pedigree_raw", "pedigree"),
    ("maturity_rm", "RM"),
    ("usage", "usage"),
    ("n_patented_progeny", "patented progeny"),
    ("n_patented_descendants", "patented descendants"),
    ("n_commercial_hybrids", "commercial hybrids"),
    ("n_hybrid_partners", "hybrid partners"),
]


def _cell(value):
    if value in (None, ""):
        return "—"
    if isinstance(value, float):
        return "{:g}".format(value)
    return html.escape(str(value))


head = "".join(
    '<th><a href="/Dossier?slug={}" target="_self">{}</a></th>'.format(
        html.escape(r["slug"], quote=True), html.escape(r["display_name"])
    )
    for r in recs
)
body = "<tr><th>protection</th>{}</tr>".format(
    "".join("<td>{}</td>".format(theme.badge(r["protection_status"])) for r in recs)
)
body += "".join(
    "<tr><th>{}</th>{}</tr>".format(
        label, "".join("<td>{}</td>".format(_cell(r.get(k))) for r in recs)
    )
    for k, label in keys
)
st.markdown(
    '<div class="cmp-wrap"><table class="cmp"><thead><tr><th></th>{}</tr></thead>'
    "<tbody>{}</tbody></table></div>".format(head, body),
    unsafe_allow_html=True,
)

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
    fig = px.bar(
        long, y="founder", x="contribution", color="inbred", barmode="group", orientation="h",
        color_discrete_sequence=LINE_COLORS, title="Expected share of each founder",
    )
    fig.update_layout(
        height=150 + (14 + 14 * len(recs)) * long["founder"].nunique(), legend_title="",
        xaxis=dict(title="", tickformat=".0%"),
        yaxis=dict(title="", categoryorder="total ascending", dtick=1),
    )
    theme.chart(fig)
    missing = [r["display_name"] for r in recs if r["display_name"] not in set(long["inbred"])]
    if missing:
        st.caption("No founder path on file for {}.".format(", ".join(missing)))
else:
    st.caption("No reconstructed founder paths for this set.")

st.subheader("Traits")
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
    num = (
        tlong.dropna(subset=["value_num"])
        .groupby(["trait_name", "unit", "inbred"], dropna=False)["value_num"].mean().reset_index()
    )
    num["trait"] = [
        "{} ({})".format(t, u) if u else t
        for t, u in zip(num["trait_name"], num["unit"].fillna(""))
    ]
    # Traits have different units, so each gets its own scale, and only traits
    # known for two or more of the lines can be compared.
    both = num.groupby("trait")["inbred"].transform("nunique") >= 2
    comparable = num[both]
    if comparable.empty:
        st.caption("No trait was measured on two or more of these lines.")
    else:
        n_traits = comparable["trait"].nunique()
        rows = -(-n_traits // 4)
        fig = px.bar(
            comparable, x="inbred", y="value_num", color="inbred", facet_col="trait",
            facet_col_wrap=4, color_discrete_sequence=LINE_COLORS,
            category_orders={"inbred": [r["display_name"] for r in recs]},
            facet_row_spacing=min(0.12, 0.45 / rows), facet_col_spacing=0.05,
        )
        fig.update_yaxes(matches=None, showticklabels=True, title="")
        fig.update_xaxes(showticklabels=False, title="")
        fig.for_each_annotation(lambda n: n.update(text=n.text.split("=", 1)[-1]))
        fig.update_layout(height=90 + 190 * rows, legend_title="")
        theme.chart(fig)
        st.caption("Values come from different patents and trials, so small gaps mean little.")
    theme.table(
        tlong, columns=["inbred", "trait_name", "value_num", "unit", "source_kind", "source_ref"]
    )
else:
    st.caption("No extracted traits for this set yet.")

if len(recs) == 2:
    st.subheader("As a hybrid")
    card = score_pair(conn, recs[0]["id"], recs[1]["id"])
    if card:
        st.caption("The same score as on the Recommend page.")
        st.markdown(theme.pair_card_html(card), unsafe_allow_html=True)

theme.disclaimer()
