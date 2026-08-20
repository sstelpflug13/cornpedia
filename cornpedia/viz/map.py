"""Pioneer-style Corn Belt county choropleth for predicted adaptation."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Tuple

import pandas as pd
import plotly.graph_objects as go

from cornpedia.config import GEO

GEOJSON_PATH = GEO / "us-counties-fips.json"

# Same 12-state crop as Pioneer "average corn yield" maps:
# ND MN WI MI / SD IA IL IN OH / NE MO / KS
PIONEER_BELT = ("38", "27", "55", "26", "46", "19", "17", "18", "39", "31", "29", "20")
STATE_ABBR = {
    "17": "IL", "18": "IN", "19": "IA", "20": "KS", "26": "MI", "27": "MN",
    "29": "MO", "31": "NE", "38": "ND", "39": "OH", "46": "SD", "55": "WI",
}

# Cream → green → orange → red, matching the Pioneer GIF look.
PIONEER_SCALE = [
    [0.00, "#F7F2C4"],
    [0.18, "#DCE58A"],
    [0.34, "#8FBF4A"],
    [0.48, "#4E9A2E"],
    [0.62, "#F0A030"],
    [0.78, "#D32F2F"],
    [1.00, "#7F1010"],
]


@lru_cache(maxsize=1)
def belt_geojson() -> dict:
    raw = json.loads(GEOJSON_PATH.read_text()) if GEOJSON_PATH.exists() else {"features": []}
    feats = []
    for feat in raw.get("features", []):
        st = str(feat.get("properties", {}).get("STATE") or "").zfill(2)
        if st in PIONEER_BELT:
            fips = st + str(feat.get("properties", {}).get("COUNTY") or "").zfill(3)
            feat = dict(feat)
            feat["id"] = fips
            feats.append(feat)
    return {"type": "FeatureCollection", "features": feats}


@lru_cache(maxsize=1)
def belt_counties() -> List[Tuple[str, str]]:
    out = []
    for feat in belt_geojson().get("features", []):
        props = feat.get("properties") or {}
        st = str(props.get("STATE") or "").zfill(2)
        county = str(props.get("COUNTY") or "").zfill(3)
        fips = st + county
        name = "{}, {}".format(props.get("NAME") or fips, STATE_ABBR.get(st, st))
        out.append((fips, name))
    out.sort()
    return out


def county_choropleth(df: pd.DataFrame, title: str = "Predicted yield") -> go.Figure:
    gj = belt_geojson()
    if not gj["features"]:
        fig = go.Figure()
        fig.update_layout(title="County shapefile missing")
        return fig

    all_fips = pd.DataFrame(belt_counties(), columns=["fips", "env_name"])
    data = df.copy() if df is not None and not df.empty else pd.DataFrame()
    if not data.empty:
        data["fips"] = data["env_key"].astype(str).str.zfill(5)
        keep = [c for c in ("fips", "predicted_value", "confidence") if c in data.columns]
        data = data[keep]
    else:
        data = pd.DataFrame(columns=["fips", "predicted_value", "confidence"])
    merged = all_fips.merge(data, on="fips", how="left")

    fig = go.Figure(
        go.Choropleth(
            geojson=gj,
            featureidkey="id",
            locations=merged["fips"],
            z=merged["predicted_value"],
            text=merged["env_name"],
            hovertemplate="%{text}<br>%{z:.1f} bu/ac<extra></extra>",
            colorscale=PIONEER_SCALE,
            marker_line_width=0.45,
            marker_line_color="#1A1A1A",
            colorbar=dict(
                title=dict(text="bu/ac", font=dict(color="#222", size=11)),
                thickness=12,
                len=0.72,
                tickfont=dict(color="#222", size=10),
                bgcolor="rgba(255,255,255,0.9)",
            ),
            zmid=None,
        )
    )
    fig.update_geos(
        visible=False,
        projection_type="conic conformal",
        projection_parallels=[38, 46],
        center=dict(lat=42.6, lon=-92.4),
        lonaxis_range=[-104.4, -80.3],
        lataxis_range=[36.7, 49.5],
        bgcolor="#FFFFFF",
        showlakes=True,
        lakecolor="#FFFFFF",
        showland=False,
        showocean=False,
        showcountries=False,
        showcoastlines=False,
        showframe=False,
        fitbounds="locations",
    )
    fig.update_layout(
        title=dict(text=title, font=dict(color="#1A1A1A", size=16), x=0.02, xanchor="left"),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        margin=dict(l=4, r=4, t=44, b=4),
        height=620,
        font=dict(color="#1A1A1A"),
    )
    return fig
