"""How inbred traits have changed over the decades, by pool and maturity."""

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
from app.dbconn import cached_measured, data_stamp, get_conn, require_conn
from cornpedia.analysis.measured import DISEASE, FLOWERING, PLANTED, TO_EMERGE
from cornpedia.analysis.trends import MATURITY, MIN_LINES, OWNERS, TRAITS, UNPLACED, decade_means, trackable, trait_lines
from cornpedia.viz import colours

theme.apply("Trait trends · Cornpedia")
require_conn()
FIRST = 1990  # few lines filed earlier have measurements
POOLS = (("SS", "Stiff Stalk", colours.SS, "triangle-up", -1.3), ("NSS", "Non-Stiff Stalk", colours.NSS, "triangle-down", 1.3))


LABEL = {"Bayer": "Bayer, DeKalb, Monsanto"}


@st.cache_data(ttl=3600, show_spinner=False)
def _lines(stamp: tuple):
    found = trait_lines(get_conn(), cached_measured())
    return found[found["decade"] >= FIRST]


def _figure(lines, means, name, decades, span) -> go.Figure:
    """One maturity group. Separate figures, so that a phone stacks them."""
    fig = go.Figure()
    count = {(m["pool"], m["decade"]): m["n"] for m in means if m["maturity"] == name}
    for pool, label, color, symbol, shift in POOLS:
        dots = lines[(lines["pool"] == pool) & (lines["maturity"] == name)]
        fig.add_scatter(
            x=dots["decade"] + shift + [(k * 7 % 13 - 6) / 8 for k in range(len(dots))], y=dots["value"], mode="markers",
            marker=dict(color=color, size=4, opacity=0.28), text=dots["line"],
            hovertemplate="%{text}: %{y:g}<extra></extra>")
        shown = [m for m in means if m["pool"] == pool and m["maturity"] == name and m["mean"] is not None]
        fig.add_scatter(
            x=[m["decade"] + shift for m in shown], y=[m["mean"] for m in shown], mode="lines+markers",
            line=dict(color=color, width=2.5), marker=dict(symbol=symbol, size=12, line=dict(color=theme.PANEL, width=1)),
            error_y=dict(array=[m["margin"] for m in shown], color=color, thickness=2, width=0),
            customdata=[[m["n"], m["margin"]] for m in shown],
            hovertemplate=label + " average %{y:.1f} ± %{customdata[1]:.1f}, %{customdata[0]} lines<extra></extra>")
    fig.update_xaxes(
        tickvals=decades, range=[FIRST - 5, decades[-1] + 5], showgrid=False, tickangle=0,
        ticktext=["{}s<br>{} SS<br>{} NSS".format(d, count.get(("SS", d), 0), count.get(("NSS", d), 0)) for d in decades])
    fig.update_yaxes(range=span)
    fig.update_layout(title=name, height=370, showlegend=False, margin=dict(l=40, r=10, t=44, b=70))
    return fig


lines = _lines(data_stamp())
st.title("Trait trends")
st.markdown("Inbred lines by the decade they were first filed for protection.")
left, right, side = st.columns([2, 1, 1], vertical_alignment="bottom")
offered = [code for code in trackable(lines) if not code.endswith(PLANTED)]
traits = left.multiselect("Traits", offered, default=["ear_length", "kernel_rows", "gdu_silk"], max_selections=6,
                          format_func=lambda code: TRAITS[code].name.replace(", from emergence", "")
                          + (", rated 1 to 9" if code in DISEASE else ""))
sizes = lines.groupby("company")["line"].nunique().sort_values(ascending=False)
firms = [name for name, n in sizes.items() if n >= 20 and name != "Not recorded"]
company = right.selectbox("Company", ["All companies"] + firms, format_func=lambda name: name if name == "All companies"
                          else "{} ({:,} lines)".format(LABEL.get(name, name), sizes[name]))
st.markdown("".join('<span class="badge badge-{}">{}</span> '.format(pool, label) for pool, label, *_ in POOLS),
            unsafe_allow_html=True)
decades = sorted(int(d) for d in lines["decade"].unique())
by_maturity = side.toggle("Split by maturity", value=True, help="Off puts every line in one chart, with or without a maturity on file.")
if company in OWNERS:
    st.caption("{} here includes {}.".format(company, {
        "Bayer": "DeKalb, Monsanto, Holden and Asgrow",
        "Syngenta": "Ciba, Funk, Northrup King, Novartis, Golden Harvest and Garst"}[company]))
part = lines if company == "All companies" else lines[lines["company"] == company]
if by_maturity:
    groups = [name for name, _, _ in MATURITY] + [UNPLACED]
else:
    part, groups = part.assign(maturity="All maturities"), ["All maturities"]
flowering = {code: [code, code + PLANTED] for code in traits if code + PLANTED in TRAITS}
for trait in [code for picked in traits for code in flowering.get(picked, [picked])]:
    of = part[part["trait"] == trait]
    if of.empty:
        st.caption("{}: nothing on file for {}.".format(TRAITS[trait].name, LABEL.get(company, company)))
        continue
    unit = "9 is the most resistant" if trait in DISEASE else TRAITS[trait].unit
    st.subheader(TRAITS[trait].name + (", " + unit if unit and unit not in TRAITS[trait].name else ""))
    means = decade_means(of)
    pad = 0.04 * (of["value"].max() - of["value"].min()) or 1
    span = [0.5, 9.5] if trait in DISEASE else [of["value"].min() - pad, of["value"].max() + pad]
    shown = [name for name in groups if name != UNPLACED or (of["maturity"] == UNPLACED).any()]
    for column, name in zip(st.columns(len(shown)), shown):
        with column:
            theme.chart(_figure(of, means, name, decades, span), key="trend_{}_{}".format(trait, name[:5]))
    if company == "All companies" and of["decade"].nunique() > 1:
        old, new = (of[of["decade"] == d]["company"] for d in (of["decade"].min(), of["decade"].max()))
        st.caption(
            "The mix of companies changes: Pioneer bred {} of the {} lines from the {}s and {} of the {} from the {}s. "
            "Pick one company to see whether a change holds inside it.".format(
                (old == "Pioneer").sum(), len(old), of["decade"].min(), (new == "Pioneer").sum(), len(new), of["decade"].max()))
if any(code in FLOWERING or code in flowering for code in traits):
    st.caption(
        "GDU are all counted from emergence here. {} comes off counts from planting, the usual gap in 21 Pioneer lines "
        "that print both. Bayer, DeKalb, Monsanto and Holden lines filed before about 2018 were converted this way. None "
        "of them prints both counts, so a step between their 2010s and 2020s may come from the count and not the corn. "
        "Days are not converted, so those from planting have their own chart. Counts whose start is unclear are left out."
        .format(TO_EMERGE))
if not traits:
    st.caption("Pick a trait to see it.")
st.caption(
    "Large marks are averages with 95% intervals, given for {} lines or more. Small dots are single lines, and the counts "
    "below each decade are lines measured. Each value comes from the line's own patent or certificate, so trials differ. "
    "A line with no printed maturity is placed by the estimate from its hybrids or parents. Lines with neither have a "
    "chart of their own.".format(MIN_LINES)
)
theme.disclaimer()
