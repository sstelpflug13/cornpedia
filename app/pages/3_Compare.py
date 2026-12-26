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

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import require_conn
from app.dbconn import cached_catalog, cached_measured
from cornpedia import maturity
from cornpedia.patent_facts import facts_of, summary
from cornpedia.queries import founder_share, get_inbred, inbred_catalog
from cornpedia.viz.colours import line_colours, shade_family
from cornpedia.viz.family_tree import group_class

theme.apply("Compare · Cornpedia")
conn = require_conn()
st.title("Compare lines")

cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
options = cat["display_name"].tolist()
name_of = dict(zip(cat["slug"], cat["display_name"]))
asked = [name_of[s] for s in str(st.query_params.get("lines") or "").split(",") if s in name_of][:4]
picks = st.multiselect(
    "Two to four lines", options, max_selections=4,
    default=asked or [n for n in ("LH287", "PH1W4R") if n in options],
)
if len(picks) < 2:
    st.info("Pick at least two lines.")
    st.stop()

recs = []
for name in picks:
    slug = cat.loc[cat["display_name"] == name, "slug"].iloc[0]
    rec = get_inbred(conn, slug)
    basis = maturity.best(rec)[1]
    rec["rm_shown"] = maturity.short(rec) + (" ({}{})".format(basis[0].lower(), basis[1:]) if maturity.approximate(rec) else "")
    rec.update(summary(facts_of(conn, [rec["id"]]).get(rec["id"], [])))
    recs.append(rec)
# Pink for Stiff Stalk and blue for Non-Stiff Stalk, with a shade of it for each line.
LINE_COLORS = dict(zip((r["display_name"] for r in recs), line_colours(
    [shade_family(r["pool"], group_class(r["pool"], r["heterotic_primary"])) for r in recs])))

keys = [
    ("pool", "pool"),
    ("heterotic_group", "heterotic group"),
    ("germplasm_origin", "origin"),
    ("pedigree_raw", "pedigree"),
    ("rm_shown", "RM"),
    ("usage", "usage"),
    ("accession", "accession no."),
    ("patent_issued", "patent issued"),
    ("patent_expires", "patent expires"),
    ("inventors", "inventors"),
    ("n_patented_progeny", "patented progeny"),
    ("n_patented_descendants", "patented descendants"),
    ("n_patented_hybrids", "patented hybrids"),
    ("n_commercial_hybrids", "all hybrids"),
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
        color_discrete_map=LINE_COLORS, title="Expected share of each founder",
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

st.subheader("Measured traits")
measured = cached_measured()
found = [
    {(title, r["name"]): r for title, records in measured.profile(rec["id"]).items() for r in records}
    for rec in recs
]
shared = [key for key in dict.fromkeys(k for f in found for k in f) if sum(key in f for f in found) >= 2]
if not shared:
    st.caption("No trait is on file for two or more of these lines.")
else:
    body = "".join(
        "<tr><th>{}</th>{}</tr>".format(
            html.escape(name),
            "".join(
                "<td>{:g} {}</td>".format(round(f[title, name]["value"], 1),
                                          "of 9" if title.startswith("Disease") else f[title, name]["unit"])
                if (title, name) in f else "<td>—</td>"
                for f in found
            ),
        )
        for title, name in shared
    )
    st.markdown(
        '<div class="cmp-wrap"><table class="cmp"><thead><tr><th></th>{}</tr></thead>'
        "<tbody>{}</tbody></table></div>".format(head, body),
        unsafe_allow_html=True,
    )
    st.caption("From each line's own patent or certificate, so the trials differ. In ratings, 9 is the most resistant.")

if len(recs) == 2:
    st.link_button("See how they are related", "/Related?a={}&b={}".format(recs[0]["slug"], recs[1]["slug"]))

theme.disclaimer()
