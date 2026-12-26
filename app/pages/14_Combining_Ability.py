"""Which inbreds make the best hybrids: general combining ability from the trials in their patents."""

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
from app.dbconn import require_conn
from cornpedia.hybrid_trials import BASES, ability_table, choices, on_file
from cornpedia.viz.colours import POOL_COLOUR, UNPLACED

theme.apply("Combining ability · Cornpedia")
conn = require_conn()
st.title("Combining ability")
st.markdown("Which inbreds make the best hybrids. **+8 bu/ac** means the line's hybrids yield about 8 bu/ac more than hybrids of "
            "the same company's other lines of like maturity, pool and year, whoever the other parent is.")
if not on_file(conn):
    st.info("The trial tables are not built. Run scripts/ingest_hybrid_trials.py.")
    st.stop()

OPEN = ("off-patent", "ex-pvp", "never-protected")
POOLS = {"SS": ("Stiff Stalk", "triangle-up"), "NSS": ("Non-Stiff Stalk", "circle"), "unknown": ("Pool not known", "x")}
bases = choices(conn)
c1, c2, c3, c4 = st.columns([1, 2.4, 1.3, 1.3], vertical_alignment="bottom")
company = c1.selectbox("Company", list(bases))
basis = c2.selectbox("Measured by", bases[company], format_func=lambda b: BASES[b][0])
pool = c3.selectbox("Pool", ["Both pools", "SS", "NSS"], format_func=lambda p: POOLS[p][0] if p in POOLS else p)
free = c4.toggle("Only lines free to use", help="Every patent and certificate on file has ended. Check before using a line.")
everyone = ability_table(conn, company, basis)
lines = everyone[(everyone["pool"] == pool) if pool in POOLS else everyone["pool"].notna()]
if free:
    lines = lines[lines["protection_status"].isin(OPEN)]
lines = lines.reset_index(drop=True)
st.caption(BASES[basis][1] + (" Bayer here includes DeKalb, Monsanto, Holden and Asgrow." if company == "Bayer" else ""))
if lines.empty:
    st.info("No line fits these choices. Older lines are under \"{}\".".format(BASES["trials"][0]) if basis != "trials" else "No line fits these choices.")
    st.stop()

both = lines.dropna(subset=["yield", "moisture"])
fig = go.Figure()
wide, tall = (both[c].max() - both[c].min() or 1 for c in ("moisture", "yield"))
named: dict = {}  # the best lines whose names do not run into each other
for line, across, up in both[["line", "moisture", "yield"]].head(40).itertuples(index=False, name=None):
    if len(named) < 8 and all(abs(across - x) > 0.07 * wide or abs(up - y) > 0.06 * tall for x, y in named.values()):
        named[line] = (across, up)
for key, (label, symbol) in POOLS.items():
    dots = both[both["pool"] == key]
    if dots.empty:
        continue
    fig.add_scatter(
        x=dots["moisture"], y=dots["yield"], mode="markers+text", name=label,
        text=[n if n in named else "" for n in dots["line"]], textposition="top center", textfont=dict(size=12),
        marker=dict(symbol=symbol, size=9, color=POOL_COLOUR.get(key, UNPLACED), opacity=0.8),
        customdata=dots[["line", "rm"]].fillna("not on file"),
        hovertemplate="<b>%{customdata[0]}</b>, RM %{customdata[1]}<br>yield %{y:+.1f} bu/ac<br>moisture %{x:+.1f} points<extra></extra>")
fig.add_hline(y=0, line=dict(color=theme.LINE, width=1))
fig.add_vline(x=0, line=dict(color=theme.LINE, width=1))
fig.add_annotation(xref="paper", yref="paper", x=0.01, y=0.99, text="More yield, drier grain", showarrow=False, font=dict(color=theme.SOFT))
fig.update_layout(
    height=460, xaxis_title="Harvest moisture, points beside like lines", yaxis_title="Yield, bu/ac beside like lines",
    legend=dict(orientation="h", y=1.08, x=1, xanchor="right"), margin=dict(l=50, r=20, t=40, b=50))
if len(both) >= 5:
    theme.chart(fig, key="gca_{}_{}".format(company, basis))

names = {"line": "inbred", "rm": "RM", "rm_from": "RM from", "yield": "yield (bu/ac)", "error": "±", "moisture": "moisture (points)",
         "test_weight": "test weight (lb/bu)", "plant_height": "plant height (cm)", "stalk_lodging": "stalk lodging (points)",
         "root_lodging": "root lodging (points)", "hybrids": "hybrids trialled", "protection_status": "status"}
order = ["line", "pool", "rm", "rm_from", "yield", "error", "moisture", "test_weight", "plant_height", "stalk_lodging", "root_lodging",
         "hybrids", "protection_status"]
shown = lines[order].rename(columns=names)
picked = theme.table(shown, height=520, on_select="rerun", selection_mode="single-row", key="gca_table")
if picked.selection.rows:
    one = lines.iloc[picked.selection.rows[0]]
    if st.button("Open {}".format(one["line"]), type="primary"):
        theme.open_inbred(one["slug"])
st.caption("{:,} lines, best yield first; a click on a heading sorts by that trait. Every number is the difference from like lines, so for "
           "moisture and lodging a minus is the better side. {}Compare lines within one list only: companies, and the lists of one company, "
           "rest on different trials.".format(
               len(lines), "Two lines closer than about three times the ± are not clearly different. " if basis == "trials" else ""))
st.download_button("Download this list (CSV)", shown.to_csv(index=False), "cornpedia_gca_{}_{}.csv".format(company.lower(), basis), "text/csv")
