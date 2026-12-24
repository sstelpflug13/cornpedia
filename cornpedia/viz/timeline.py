"""Patent / PVP protection timeline."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from cornpedia.config import AS_OF
from cornpedia.status import parse_date


def protection_timeline(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if df is None or df.empty:
        fig.update_layout(title="No protection records", height=220)
        return fig
    y = 0
    labels = []
    for rec in df.to_dict("records"):
        start = parse_date(rec.get("application_date")) or parse_date(rec.get("issue_date")) or parse_date(rec.get("certification_date"))
        end = parse_date(rec.get("expiration_date")) or parse_date(rec.get("term_expiration_date"))
        if start is None and end is None:
            continue
        if start is None:
            start = end
        if end is None:
            end = AS_OF
        color = "#FF8A5C" if rec.get("kind") == "patent" else "#3EE0C5"
        label = "{} {}".format(rec.get("kind") or "", rec.get("number") or "").strip()
        fig.add_trace(go.Scatter(
            x=[start.isoformat(), end.isoformat()], y=[y, y], mode="lines+markers",
            line=dict(width=10, color=color),
            marker=dict(size=10, color=color),
            name=label,
            hovertemplate="%{x}<extra>%{fullData.name}</extra>",
        ))
        labels.append(label)
        y += 1
    fig.add_vline(x=AS_OF.isoformat(), line_dash="dot", line_color="#C9D4CA",
                  annotation_text="as of {}".format(AS_OF.isoformat()), annotation_position="top")
    fig.update_layout(
        height=max(220, 80 + 36 * max(1, y)),
        plot_bgcolor="#080C10", paper_bgcolor="#080C10",
        yaxis=dict(tickvals=list(range(y)), ticktext=labels, range=[-0.7, y - 0.3]),
        showlegend=False,
        margin=dict(l=20, r=20, t=40, b=40),
    )
    return fig
