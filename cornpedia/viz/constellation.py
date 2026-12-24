"""Interactive heterotic 'brain': force layout with SS/NSS columns."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd
import plotly.graph_objects as go

from app.theme import PAPER, TEXT

HET_COLOR = {
    "BSSS": "#FFD60A",
    "Iodent": "#00F0FF",
    "Lancaster": "#B388FF",
    "Midland": "#FF2E93",
    "W153R": "#FF6E40",
    "Reid": "#F4A261",
    "Tropical": "#FF8A00",
    "Unrelated": "#90A4AE",
    "Unknown": "#607080",
}

MUST_LABEL = {
    "B73", "Mo17", "PHG29", "PHP02", "PHG47", "PHW52", "PHG39", "PHR03", "PHZ51",
    "LH132", "LH82", "3IIH6", "CV995128", "I294213", "PH1W4R", "PH207",
    "LH195", "LH244", "LH123", "Oh43", "PZ7012", "PA2121",
}


def _het_key(rec) -> str:
    h = rec.get("heterotic_primary") or "Unknown"
    if h in HET_COLOR:
        return h
    u = str(h).upper()
    if "BSSS" in u or "STIFF" in u:
        return "BSSS"
    if "IODENT" in u:
        return "Iodent"
    if "TROP" in u or "SUWAN" in u or "AMARILLO" in u or "ARGENTINE" in u:
        return "Tropical"
    if "LANC" in u or "OH43" in u:
        return "Lancaster"
    if "MIDLAND" in u or "OH7" in u:
        return "Midland"
    if "W153" in u:
        return "W153R"
    return "Unknown"


def _impact(rec) -> float:
    return float(rec.get("n_commercial_hybrids") or 0) + 2.0 * float(
        rec.get("n_patented_progeny") or 0
    )


def _layout(picked):
    """Spring layout with a hard SS-left / NSS-right bias."""
    try:
        import networkx as nx
    except ImportError:
        return _grid_layout(picked)

    graph = nx.Graph()
    for rec in picked:
        graph.add_node(int(rec["id"]), pool=rec.get("pool"), het=rec["_het"])
    for rec in picked:
        for nb in rec.get("_neighbors") or ():
            if graph.has_node(nb) and nb != rec["id"]:
                graph.add_edge(int(rec["id"]), int(nb))

    seed = {}
    het_y = {
        "BSSS": 0.78, "Iodent": 0.52, "Lancaster": 0.32,
        "Tropical": 0.22, "Midland": 0.16, "W153R": 0.10, "Reid": 0.64, "Unknown": 0.05,
    }
    for rec in picked:
        nid = int(rec["id"])
        x0 = -0.85 if rec.get("pool") == "SS" else 0.85
        y0 = het_y.get(rec["_het"], 0.4)
        seed[nid] = (x0, y0)

    if graph.number_of_nodes() == 0:
        return {}
    raw = nx.spring_layout(
        graph, pos=seed, seed=7, k=0.55, iterations=55, weight=None
    )
    pos = {}
    for nid, (x, y) in raw.items():
        pool = graph.nodes[nid].get("pool")
        # Keep pools in their hemispheres so the graph stays a brain, not a pile.
        if pool == "SS":
            x = -0.55 + 0.38 * max(-1.0, min(1.0, x))
        elif pool == "NSS":
            x = 0.55 + 0.38 * max(-1.0, min(1.0, x))
        pos[nid] = (float(x), float(y))
    return pos


def _grid_layout(picked):
    cells = defaultdict(list)
    for rec in picked:
        cells[(rec.get("pool"), rec["_het"])].append(rec)
    het_y = {
        "BSSS": 0.80, "Iodent": 0.55, "Lancaster": 0.32,
        "Tropical": 0.22, "Midland": 0.14, "W153R": 0.08, "Reid": 0.66, "Unknown": 0.04,
    }
    pos = {}
    for (pool, het), rows in cells.items():
        base_x = -0.7 if pool == "SS" else 0.7
        base_y = het_y.get(het, 0.4)
        n = len(rows)
        for i, rec in enumerate(rows):
            dx = (i - (n - 1) / 2.0) * 0.08
            pos[int(rec["id"])] = (base_x + dx, base_y + ((i % 2) - 0.5) * 0.05)
    return pos


def constellation_figure(nodes: pd.DataFrame, edges: pd.DataFrame) -> go.Figure:
    if nodes is None or nodes.empty:
        fig = go.Figure()
        fig.update_layout(title="No constellation nodes", paper_bgcolor=PAPER)
        return fig

    recs = []
    for rec in nodes.to_dict("records"):
        if rec.get("pool") not in {"SS", "NSS"}:
            continue
        rec = dict(rec)
        rec["_het"] = _het_key(rec)
        rec["_impact"] = _impact(rec)
        recs.append(rec)
    if not recs:
        fig = go.Figure()
        fig.update_layout(title="No SS/NSS nodes", paper_bgcolor=PAPER)
        return fig

    recs.sort(key=lambda r: (0 if r["display_name"] in MUST_LABEL else 1, -r["_impact"]))
    picked = recs[:120]
    keep = {int(r["id"]) for r in picked}

    neighbors = defaultdict(set)
    edge_rows = []
    if edges is not None and not edges.empty:
        for rec in edges.to_dict("records"):
            a, b = int(rec["source"]), int(rec["target"])
            if a not in keep or b not in keep:
                continue
            neighbors[a].add(b)
            neighbors[b].add(a)
            edge_rows.append(rec)
    for rec in picked:
        rec["_neighbors"] = neighbors.get(int(rec["id"]), set())

    pos = _layout(picked)
    by_id = {int(r["id"]): r for r in picked}

    fig = go.Figure()
    if edge_rows:
        top = sorted(edge_rows, key=lambda r: -float(r.get("n") or 0))[:160]
        ex, ey = [], []
        for rec in top:
            a, b = pos.get(int(rec["source"])), pos.get(int(rec["target"]))
            if not a or not b:
                continue
            ex += [a[0], b[0], None]
            ey += [a[1], b[1], None]
        fig.add_trace(
            go.Scatter(
                x=ex, y=ey, mode="lines",
                line=dict(color="rgba(231,240,232,0.16)", width=1.1),
                hoverinfo="none", showlegend=False,
            )
        )

    # One trace per het so the legend is useful and clicks stay on nodes.
    by_het = defaultdict(list)
    for rec in picked:
        if int(rec["id"]) in pos:
            by_het[rec["_het"]].append(rec)

    for het in ("BSSS", "Iodent", "Lancaster", "Tropical", "Midland", "W153R", "Reid", "Unknown"):
        rows = by_het.get(het) or []
        if not rows:
            continue
        xs, ys, sizes, labels, hovers, custom = [], [], [], [], [], []
        for rec in rows:
            x, y = pos[int(rec["id"])]
            xs.append(x)
            ys.append(y)
            hy = float(rec.get("n_commercial_hybrids") or 0)
            sizes.append(14 + min(28, rec["_impact"] * 0.35 + hy * 0.2))
            name = rec["display_name"]
            labels.append(name if name in MUST_LABEL or rec["_impact"] >= 12 else "")
            hovers.append(
                "<b>{}</b><br>{} · {}<br>{} commercial hybrids"
                "<br>{} patented progeny<br>admix {}<br>click → dossier".format(
                    name, rec.get("pool"), het,
                    int(hy), int(rec.get("n_patented_progeny") or 0),
                    "{:.0%}".format(rec["admixture"]) if rec.get("admixture") is not None else "—",
                )
            )
            custom.append(rec.get("slug") or "")
        fig.add_trace(
            go.Scatter(
                x=xs, y=ys, mode="markers+text",
                name=het,
                marker=dict(
                    size=sizes, color=HET_COLOR.get(het, "#90A4AE"),
                    line=dict(color="#05070A", width=1.2),
                    opacity=0.95,
                ),
                text=labels, textposition="top center",
                textfont=dict(size=11, color=TEXT, family="Space Grotesk, sans-serif"),
                hovertext=hovers, hoverinfo="text",
                customdata=custom,
            )
        )

    fig.update_layout(
        title="Heterotic brain — commercial hubs, SS left / NSS right",
        xaxis=dict(visible=False, range=[-1.25, 1.25]),
        yaxis=dict(visible=False, range=[-0.15, 1.15]),
        paper_bgcolor=PAPER, plot_bgcolor=PAPER,
        height=720, margin=dict(l=16, r=16, t=56, b=16),
        legend=dict(orientation="h", y=1.04, x=0.0, font=dict(size=11)),
        annotations=[
            dict(x=-0.55, y=1.08, text="SS  ·  female", showarrow=False,
                 font=dict(color="#FFD60A", size=13, family="IBM Plex Mono")),
            dict(x=0.55, y=1.08, text="NSS  ·  male", showarrow=False,
                 font=dict(color="#00F0FF", size=13, family="IBM Plex Mono")),
        ],
        clickmode="event+select",
        uirevision="brain",
    )
    # keep by_id referenced so a future hover extension can use it
    fig._nodes_by_id = by_id
    return fig
