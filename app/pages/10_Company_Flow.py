"""Where each company's lines came from, by decade."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import cached_hybrid_origins, require_conn
from cornpedia.analysis.company_flow import MAIN, OTHER, OWN, PUBLIC, UNKNOWN, CompanyFlow

theme.apply("Company flow · Cornpedia")
require_conn()

COLORS = {
    "Pioneer": "#e0a51c", "DeKalb": "#ec6486", "Holden": "#5b9ee6", PUBLIC: "#7fc08a",
    "Monsanto": "#b79cf2", "Syngenta": "#f08a5d", OTHER: "#968d82", UNKNOWN: "#3a3541", OWN: "#5d5766",
}
SMALL = set(MAIN) - set(COLORS)  # too few lines for a colour of their own


@st.cache_data(ttl=3600, show_spinner=False)
def _table() -> pd.DataFrame:
    return pd.DataFrame(CompanyFlow(cached_hybrid_origins()).table())


def _faded(color: str, alpha: float = 0.5) -> str:
    return "rgba({},{},{},{})".format(*(int(color[i:i + 2], 16) for i in (1, 3, 5)), alpha)


def _sankey(moved: pd.DataFrame) -> go.Figure:
    givers = moved.groupby("source")["lines"].sum().sort_values(ascending=False).index.tolist()
    takers = moved.groupby("company")["lines"].sum().sort_values(ascending=False).index.tolist()
    node = {("from", n): i for i, n in enumerate(givers)}
    node.update({("to", n): len(givers) + i for i, n in enumerate(takers)})
    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(
            label=[n for _, n in node], color=[COLORS[n] for _, n in node],
            pad=20, thickness=16, line=dict(width=0),
            hovertemplate="%{label}: %{value:.0f} lines' worth<extra></extra>",
        ),
        link=dict(
            source=[node["from", s] for s in moved["source"]],
            target=[node["to", c] for c in moved["company"]],
            value=moved["lines"], color=[_faded(COLORS[s]) for s in moved["source"]],
            hovertemplate="%{source.label} to %{target.label}: %{value:.0f} lines' worth<extra></extra>",
        ),
        textfont=dict(color=theme.INK, size=15, family="Figtree, sans-serif"),
    ))
    fig.update_layout(height=520, margin=dict(l=4, r=4, t=10, b=10))
    return fig


table = _table()
table["source"] = table["source"].where(~table["source"].isin(SMALL), OTHER)
table["taker"] = table["company"].where(~table["company"].isin(SMALL), OTHER)

st.title("Company flow")
st.markdown(
    "Which companies and public programs bred the parents of each other's lines. Every line's "
    "published pedigree is walked back until it leaves the company that filed it."
)
decades = [d for d in sorted(table["decade"].unique()) if 1980 <= d <= 2010]
picked = st.segmented_control(
    "Lines first filed in the", ["All"] + decades, default="All",
    format_func=lambda d: "All decades" if d == "All" else "{}s".format(d),
)
part = table if picked in ("All", None) else table[table["decade"] == picked]
moved = (
    part[~part["source"].isin([OWN, UNKNOWN])]
    .rename(columns={"company": "filed_by", "taker": "company"})
    .groupby(["source", "company"], as_index=False)["lines"].sum()
)
moved = moved[(moved["lines"] >= 0.5) & (moved["source"] != moved["company"])]
left, right = st.columns(2)
left.markdown("**Bred by**")
right.markdown('<div style="text-align:right"><b>Used by</b></div>', unsafe_allow_html=True)
theme.chart(_sankey(moved))
st.caption(
    "Bands count lines' worth of ancestry: a line that is half Pioneer adds half a line. "
    "Material that stayed inside one company is not drawn."
)

st.header("One company through time")
counts = table.drop_duplicates(["company", "decade"]).groupby("company")["n_lines"].sum()
firm = st.selectbox("Company", [c for c in counts.sort_values(ascending=False).index if c in MAIN], index=1)
own = table[(table["company"] == firm) & table["decade"].isin(decades)]
size = own.drop_duplicates("decade").set_index("decade")["n_lines"]
share = own.groupby(["decade", "source"])["lines"].sum().unstack(fill_value=0)
share = share.div(share.sum(axis=1), axis=0)
fig = go.Figure()
order = [s for s in COLORS if s in share.columns]
for source in sorted(order, key=lambda s: (s == UNKNOWN, s == OWN, -share[s].sum())):
    fig.add_trace(go.Bar(
        y=["{}s, {} lines".format(d, size[d]) for d in share.index], x=share[source], name=source,
        orientation="h", marker=dict(color=COLORS[source], line=dict(color=theme.PANEL, width=2)),
        text=["{:.0%}".format(v) if v >= 0.07 else "" for v in share[source]],
        textposition="inside", insidetextanchor="middle", textangle=0,
        textfont=dict(color=theme.INK if source in (UNKNOWN, OWN) else "#17141c", size=14),
        hovertemplate=source + ": %{x:.0%}<extra></extra>",
    ))
fig.update_layout(
    barmode="stack", bargap=0.35, height=150 + 62 * len(share),
    xaxis=dict(visible=False, range=[0, 1]), yaxis=dict(autorange="reversed", title=""),
    legend=dict(orientation="h", traceorder="normal", y=-0.08, yanchor="top"),
    margin=dict(l=4, r=4, t=10, b=10),
)
theme.chart(fig)
theme.table(
    own.groupby(["decade", "source"], as_index=False)["lines"].sum()
    .sort_values(["decade", "lines"], ascending=[True, False]).round({"lines": 1})
)
theme.disclaimer(
    "Counted from published pedigrees and the company on file for each line. Companies stay separate as "
    "they were when the line was filed, except that Bayer's lines count under Monsanto. DeKalb was bought "
    "by Monsanto in 1998, and Holden in 1997, so later flow between them is inside one group. "
    "\"Not recorded\" is a parent with no known owner. The 2020s are left out, because few pedigrees "
    "from that decade are on file."
)
