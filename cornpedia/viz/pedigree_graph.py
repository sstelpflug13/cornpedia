"""Interactive pedigree network (NetworkX layout + Plotly)."""

from __future__ import annotations

from typing import Iterable, Optional, Sequence

import networkx as nx
import pandas as pd
import plotly.graph_objects as go

STATUS_COLOR = {
    "on-patent": "#C2410C",
    "on-pvp": "#B45309",
    "off-patent": "#15803D",
    "ex-pvp": "#0F766E",
    "never-protected": "#64748B",
    "pending-pvp": "#7C3AED",
}


def build_figure(
    nodes: pd.DataFrame,
    edges: pd.DataFrame,
    focus_id: Optional[int] = None,
    color_by: str = "protection_status",
    title: str = "Pedigree network",
) -> go.Figure:
    G = nx.DiGraph()
    for rec in nodes.to_dict("records"):
        G.add_node(int(rec["id"]), **rec)
    for rec in edges.to_dict("records"):
        if pd.isna(rec.get("parent_id")) or pd.isna(rec.get("child_id")):
            continue
        G.add_edge(int(rec["parent_id"]), int(rec["child_id"]), role=rec.get("role"))
    if len(G) == 0:
        fig = go.Figure()
        fig.update_layout(title="No pedigree edges for this selection")
        return fig

    try:
        pos = nx.nx_agraph.graphviz_layout(G, prog="dot")
    except Exception:
        try:
            pos = nx.multipartite_layout(G, subset_key="gen") if "gen" in nodes.columns else None
        except Exception:
            pos = None
        if pos is None:
            pos = nx.spring_layout(G, seed=7, k=1.1 / max(1, len(G)) ** 0.5)

    edge_x, edge_y = [], []
    for u, v in G.edges():
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        edge_x += [x0, x1, None]
        edge_y += [y0, y1, None]
    edge_trace = go.Scatter(
        x=edge_x, y=edge_y, mode="lines",
        line=dict(width=1.2, color="rgba(82,82,70,0.45)"),
        hoverinfo="none", showlegend=False,
    )

    xs, ys, texts, colors, sizes, custom = [], [], [], [], [], []
    for nid, data in G.nodes(data=True):
        x, y = pos[nid]
        xs.append(x)
        ys.append(y)
        name = data.get("display_name") or str(nid)
        status = data.get("protection_status") or "never-protected"
        het = data.get("heterotic_primary") or "—"
        nh = data.get("n_commercial_hybrids") or 0
        texts.append(
            "<b>{}</b><br>status: {}<br>group: {}<br>hybrids: {}".format(name, status, het, nh)
        )
        if color_by == "heterotic_primary":
            colors.append(str(het))
        else:
            colors.append(STATUS_COLOR.get(status, "#94A3B8"))
        sizes.append(22 if nid == focus_id else 12 + min(18, int(nh or 0)))
        custom.append(data.get("slug") or "")

    if color_by == "heterotic_primary":
        node_trace = go.Scatter(
            x=xs, y=ys, mode="markers+text", text=[G.nodes[n].get("display_name", "") for n in G.nodes()],
            textposition="top center", textfont=dict(size=10, color="#E7F0E8"),
            marker=dict(size=sizes, color=xs, colorscale="Sunset", line=dict(width=1, color="#44403C")),
            hovertext=texts, hoverinfo="text", customdata=custom, showlegend=False,
        )
        # recolor by het category using discrete mapping
        het_vals = [G.nodes[n].get("heterotic_primary") or "—" for n in G.nodes()]
        palette = {
            "BSSS": "#CA8A04", "Lancaster": "#2563EB", "Iodent": "#16A34A",
            "W153R": "#DB2777", "Unrelated": "#78716C", "—": "#A8A29E",
        }
        node_trace.marker.color = [palette.get(h, "#A8A29E") for h in het_vals]
    else:
        node_trace = go.Scatter(
            x=xs, y=ys, mode="markers+text",
            text=[G.nodes[n].get("display_name", "") for n in G.nodes()],
            textposition="top center", textfont=dict(size=10, color="#E7F0E8"),
            marker=dict(size=sizes, color=colors, line=dict(width=1.4, color="#1C1917")),
            hovertext=texts, hoverinfo="text", customdata=custom, showlegend=False,
        )

    fig = go.Figure(data=[edge_trace, node_trace])
    fig.update_layout(
        title=title,
        showlegend=False,
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        plot_bgcolor="#080C10",
        paper_bgcolor="#080C10",
        margin=dict(l=10, r=10, t=40, b=10),
        height=560,
    )
    return fig


def filter_nodes(
    nodes: pd.DataFrame,
    statuses: Optional[Sequence[str]] = None,
    hets: Optional[Sequence[str]] = None,
    min_descendants: int = 0,
) -> pd.DataFrame:
    out = nodes.copy()
    if statuses:
        out = out[out["protection_status"].isin(list(statuses))]
    if hets:
        out = out[out["heterotic_primary"].isin(list(hets))]
    if min_descendants and "n_commercial_hybrids" in out.columns:
        out = out[out["n_commercial_hybrids"].fillna(0) >= min_descendants]
    return out
