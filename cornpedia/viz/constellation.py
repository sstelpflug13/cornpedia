"""Which parents are used together: the busiest SS lines against the busiest NSS lines."""

from __future__ import annotations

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
    "Other": "#90A4AE",
}

PER_SIDE = 24


def _het_key(rec) -> str:
    h = rec.get("heterotic_primary") or ""
    if h in HET_COLOR:
        return h
    u = str(h).upper()
    if u.startswith("NON"):
        return "Other"
    for token, group in (
        ("BSSS", "BSSS"), ("STIFF", "BSSS"), ("IODENT", "Iodent"),
        ("TROP", "Tropical"), ("SUWAN", "Tropical"), ("LANC", "Lancaster"),
        ("OH43", "Lancaster"), ("MIDLAND", "Midland"), ("OH7", "Midland"), ("W153", "W153R"),
    ):
        if token in u:
            return group
    return "Other"


def _pair_counts(edges: pd.DataFrame, pool: dict) -> dict:
    """{(ss_id, nss_id): shared hybrids}, ignoring same-pool pairs."""
    pairs = {}
    for rec in edges.to_dict("records"):
        a, b = int(rec["source"]), int(rec["target"])
        if pool.get(a) == "NSS" and pool.get(b) == "SS":
            a, b = b, a
        if pool.get(a) == "SS" and pool.get(b) == "NSS":
            pairs[(a, b)] = pairs.get((a, b), 0) + int(rec.get("n") or 0)
    return pairs


def _choose(pairs: dict, per_side: int) -> tuple:
    """Busiest lines on each side, dropping any with no partner left on the chart."""
    ss, nss = {}, {}
    for (a, b), n in pairs.items():
        ss[a] = ss.get(a, 0) + n
        nss[b] = nss.get(b, 0) + n
    left = sorted(ss, key=lambda i: (-ss[i], i))[:per_side]
    right = sorted(nss, key=lambda i: (-nss[i], i))[:per_side]
    kept = {k: n for k, n in pairs.items() if k[0] in left and k[1] in right}
    return (
        [i for i in left if any(k[0] == i for k in kept)],
        [i for i in right if any(k[1] == i for k in kept)],
        kept,
    )


def _untangle(left: list, right: list, pairs: dict) -> tuple:
    """Order both columns by the average position of their partners (fewer crossings)."""
    for _ in range(12):
        for near, far, side in ((left, right, 0), (right, left, 1)):
            rank = {i: k for k, i in enumerate(far)}

            def centre(i, rank=rank, side=side):
                hits = [(rank[k[1 - side]], n) for k, n in pairs.items() if k[side] == i]
                return sum(r * n for r, n in hits) / sum(n for _, n in hits)

            near.sort(key=lambda i: (centre(i), i))
    return left, right


def _empty(text: str) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(title=text, height=220, xaxis_visible=False, yaxis_visible=False)
    return fig


def constellation_figure(
    nodes: pd.DataFrame, edges: pd.DataFrame, per_side: int = PER_SIDE
) -> go.Figure:
    if nodes is None or nodes.empty or edges is None or edges.empty:
        return _empty("No commercial hybrids between SS and NSS lines on file")
    by_id = {int(r["id"]): r for r in nodes.to_dict("records")}
    pairs = _pair_counts(edges, {i: r.get("pool") for i, r in by_id.items()})
    left, right, pairs = _choose(pairs, per_side)
    if not pairs:
        return _empty("No commercial hybrids between SS and NSS lines on file")
    left, right = _untangle(left, right, pairs)

    def heights(ids):
        n = len(ids)
        return {i: 1.0 - (k + 0.5) / n for k, i in enumerate(ids)}

    ly, ry = heights(left), heights(right)
    fig = go.Figure()
    # Three weights are enough to see the repeated crosses.
    for low, high, width, alpha in ((1, 1, 1.0, 0.22), (2, 3, 1.8, 0.42), (4, 10**6, 3.2, 0.75)):
        xs, ys = [], []
        for (a, b), n in pairs.items():
            if low <= n <= high:
                xs += [0, 1, None]
                ys += [ly[a], ry[b], None]
        if xs:
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                line=dict(color="rgba(198,214,200,{})".format(alpha), width=width),
            ))

    seen = set()
    for ids, pos, x, side in ((left, ly, 0, "middle left"), (right, ry, 1, "middle right")):
        for het in HET_COLOR:
            rows = [i for i in ids if _het_key(by_id[i]) == het]
            if not rows:
                continue
            recs = [by_id[i] for i in rows]
            fig.add_trace(go.Scatter(
                x=[x] * len(rows), y=[pos[i] for i in rows], mode="markers+text", name=het,
                legendgroup=het, showlegend=het not in seen,
                marker=dict(
                    size=[9 + min(17, 0.35 * float(r.get("n_commercial_hybrids") or 0)) for r in recs],
                    color=HET_COLOR[het], line=dict(color="#05070A", width=1.2),
                ),
                text=["  {}  ".format(r["display_name"]) for r in recs],
                textposition=side, cliponaxis=False,
                textfont=dict(size=12, color=TEXT),
                hovertext=[
                    "<b>{}</b><br>{} · {}<br>{} commercial hybrids<br>{} patented progeny"
                    "<br>click to open".format(
                        r["display_name"], r.get("pool"), het,
                        int(r.get("n_commercial_hybrids") or 0),
                        int(r.get("n_patented_progeny") or 0),
                    )
                    for r in recs
                ],
                hoverinfo="text", customdata=[r.get("slug") or "" for r in recs],
            ))
            seen.add(het)

    fig.update_layout(
        xaxis=dict(visible=False, range=[-0.28, 1.28], fixedrange=True),
        yaxis=dict(visible=False, range=[-0.01, 1.01], fixedrange=True),
        paper_bgcolor=PAPER, plot_bgcolor=PAPER,
        height=140 + 25 * max(len(left), len(right)),
        margin=dict(l=8, r=8, t=78, b=12),
        legend=dict(orientation="h", x=0.5, xanchor="center", y=1.0, yanchor="bottom",
                    font=dict(size=12), itemsizing="constant"),
        annotations=[
            dict(x=x, y=1.0, yref="paper", yshift=38, text=text, showarrow=False,
                 font=dict(color=TEXT, size=13))
            for x, text in ((0, "Stiff Stalk (SS)"), (1, "Non-Stiff Stalk (NSS)"))
        ],
        clickmode="event+select", uirevision="hubs",
    )
    return fig
