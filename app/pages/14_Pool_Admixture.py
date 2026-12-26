"""How much of each line's pedigree comes from the opposing heterotic pool, by company and decade."""

from __future__ import annotations

import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import cached_pool_mix, data_stamp, require_conn
from cornpedia.analysis.admixture import by_decade, crosses_by_decade
from cornpedia.analysis.trends import MIN_LINES, OWNERS
from cornpedia.viz import colours

theme.apply("Pool admixture · Cornpedia")
require_conn()
POOLS = (("SS", "Stiff Stalk", "Non-Stiff Stalk"), ("NSS", "Non-Stiff Stalk", "Stiff Stalk"))
COLOR = colours.POOL_COLOUR
FIRST = 1980  # five lines on file were filed earlier


@st.cache_data(ttl=3600, show_spinner=False)
def _lines(stamp: tuple):
    found = cached_pool_mix().table()
    return found[found["decade"] >= FIRST]


def _trend(points, pool, decades, top, note) -> go.Figure:
    """One line per company. Open circles mark a decade where over half of the ancestry is not recorded."""
    fig = go.Figure()
    for company in SHOWN:
        of = points[(points["company"] == company) & (points["pool"] == pool)].set_index("decade").reindex(decades)
        if of["rate"].notna().sum() == 0:
            continue
        color = colours.company_colour(company)
        fill = [theme.PANEL if thin else color for thin in of["thin"].eq(True)]
        # The key shows a plain line, because open and filled circles mean something here.
        fig.add_scatter(x=[None], y=[None], name=company, mode="lines", line=dict(color=color, width=4))
        fig.add_scatter(
            x=decades, y=of["rate"], showlegend=False, mode="lines+markers", line=dict(color=color, width=2.5),
            marker=dict(size=11, color=fill, line=dict(color=color, width=2.5)), customdata=of[["n", "detail"]].to_numpy(),
            hovertemplate="%{y:.1%} in the %{x}s<br>" + note + "<extra>" + company + "</extra>")
    fig.update_xaxes(tickvals=decades, ticktext=["{}s".format(d) for d in decades],
                     range=[decades[0] - 4, decades[-1] + 4], showgrid=False)
    fig.update_yaxes(range=[-0.05 * top, top], tickformat=".0%", zeroline=False)
    fig.update_layout(height=340, margin=dict(l=40, r=10, t=10, b=70), legend=dict(orientation="h", y=-0.14, yanchor="top"))
    return fig


def _makeup(means, pool, label, other) -> go.Figure:
    """Whole pedigrees of one company's lines, with the part nobody published."""
    fig = go.Figure()
    rows = ["{}s, {} lines".format(d, n) for d, n in zip(means["decade"], means["n"])]
    parts = (("opposing", other, COLOR["NSS" if pool == "SS" else "SS"], "#17141c"),
             ("own", label, COLOR[pool], "#17141c"), ("unknown", "Not recorded", colours.COMPANY_COLOUR["Not recorded"], theme.INK))
    for column, name, color, ink in parts:
        fig.add_bar(
            y=rows, x=means[column], name=name, orientation="h", marker=dict(color=color, line=dict(color=theme.PANEL, width=2)),
            text=["{:.0%}".format(v) if v >= 0.06 else "" for v in means[column]], textposition="inside",
            insidetextanchor="middle", textangle=0, textfont=dict(color=ink, size=14),
            hovertemplate=name + ": %{x:.1%}<extra></extra>")
    fig.update_layout(
        barmode="stack", bargap=0.35, uniformtext=dict(minsize=11, mode="hide"), height=110 + 48 * len(means), xaxis=dict(visible=False, range=[0, 1]),
        yaxis=dict(autorange="reversed", title=""), margin=dict(l=4, r=4, t=10, b=10),
        legend=dict(orientation="h", traceorder="normal", y=-0.05, yanchor="top"))
    return fig


every = _lines(data_stamp())
st.title("Pool admixture")
st.markdown("The share of a line's pedigree that comes from the opposing heterotic pool, by company and decade of first filing.")
unsourced = int((~every["sourced"]).sum())
if st.toggle("Include {:,} lines whose own pool has no public source".format(unsourced), value=False):
    lines = every
else:
    lines = every[every["sourced"]]
means = by_decade(lines)
decades = sorted(int(d) for d in lines["decade"].unique())
sizes = lines.groupby("company").size().sort_values(ascending=False)
SHOWN = [c for c in sizes.index if c != "Not recorded" and means.loc[means["company"] == c, "rate"].notna().any()]
crosses = crosses_by_decade(lines)
crosses = crosses.assign(detail=crosses["crossed"], thin=False)
shares = means.assign(detail=means["unknown"], thin=means["unknown"] > 0.5)
CHARTS = (
    ("New crosses between the pools", "Lines bred directly from both pools, out of those whose parents' pools are known.",
     crosses, "%{customdata[1]:.0f} of %{customdata[0]:.0f} lines"),
    ("Opposing ancestry carried", "Part of the recorded ancestry that is from the opposing pool, however old the cross. One "
     "widely used line can hold this up for decades after anyone last crossed the pools.",
     shares, "%{customdata[0]:.0f} lines, %{customdata[1]:.0%} of their ancestry not recorded"),
)
for title, about, points, note in CHARTS:
    st.header(title)
    st.caption(about)
    top = max(0.05, 1.12 * points.loc[points["company"].isin(SHOWN), "rate"].max())
    for column, (pool, label, _) in zip(st.columns(2), POOLS):
        with column:
            st.subheader("{} lines".format(label))
            theme.chart(_trend(points, pool, decades, top, note), key="trend_{}_{}".format(title[:3], pool))
blank = [c for c in sizes.index if c not in SHOWN and c != "Not recorded" and sizes[c] >= 50]
st.caption(
    "An open circle means that over half of the ancestry is not recorded, so the figure rests on the rest. A decade "
    "is left out with fewer than {} lines to go on.".format(MIN_LINES)
    + (" That leaves out {} altogether.".format(" and ".join(blank)) if blank else "")
)

st.header("One company through time")
company = st.selectbox("Company", SHOWN + blank, format_func=lambda c: "{} ({:,} lines)".format(c, sizes[c]))
if company in OWNERS:
    st.caption("{} here includes {}.".format(company, {
        "Bayer": "DeKalb, Monsanto, Holden and Asgrow",
        "Syngenta": "Ciba, Funk, Northrup King, Novartis, Golden Harvest and Garst"}[company]))
mine = lines[lines["company"] == company]
for column, (pool, label, other) in zip(st.columns(2), POOLS):
    with column:
        of = mine[mine["pool"] == pool]
        st.subheader("{} lines".format(label))
        if of.empty:
            st.caption("None on file.")
            continue
        theme.chart(_makeup(means[(means["company"] == company) & (means["pool"] == pool)], pool, label, other),
                    key="makeup_" + pool)
        crossed = cached_pool_mix().top_crosses(of["id"].tolist())
        if crossed:
            st.caption("The {} share came in mostly through {}.".format(
                other, ", ".join("{} ({}) {:.0%}".format(c["line"], c["pedigree"], c["part"]) for c in crossed)))

st.subheader("{} lines with the most opposing ancestry".format(company))
crossed = mine[mine["opposing"] > 0].sort_values("opposing", ascending=False).head(100)
if crossed.empty:
    st.caption("None of its recorded pedigrees reach the opposing pool.")
else:
    theme.table(crossed.round({"opposing": 2, "unknown": 2}),
                columns=["line", "pool", "year", "opposing", "unknown", "pedigree_raw"])
st.caption(
    "Each published pedigree is walked back to its oldest recorded ancestors, and each of those counts for the pool it is "
    "filed under. Tropical and other unrelated ancestors are filed as Non-Stiff Stalk. A Pioneer hybrid such as P3540 counts half for each pool, where a line bred "
    "straight out of it is filed under both. A founder such as PHG39 also stands "
    "for the parents it was never published with. Everything else that is undisclosed, or has no sourced pool, stays not recorded."
)
theme.disclaimer("Expected shares from pedigrees, not measured with markers. Two sister lines can carry quite different amounts.")
