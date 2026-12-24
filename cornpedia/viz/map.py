"""Pioneer-style Corn Belt county choropleth for predicted adaptation."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import List, Tuple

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

# Dark to bright: a better maturity match is brighter. Red is not used, because
# readers take it as a warning.
BACKGROUND = "#080C10"
FIT_SCALE = [[0.0, "#10201A"], [0.35, "#24583A"], [0.7, "#7DB53C"], [1.0, "#E4FF8F"]]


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


def county_choropleth(df: pd.DataFrame, title: str = "RM-zone fitness") -> go.Figure:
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
            hovertemplate="%{text}<br>fit %{z:.0f} of 100<extra></extra>",
            colorscale=FIT_SCALE,
            zmin=0,
            zmax=100,
            marker_line_width=0.45,
            marker_line_color="#05070A",
            colorbar=dict(
                title=dict(text="fit (0–100)", font=dict(size=11)),
                thickness=12,
                len=0.72,
                tickfont=dict(size=10),
            ),
        )
    )
    fig.update_geos(
        visible=False,
        projection_type="conic conformal",
        projection_parallels=[38, 46],
        center=dict(lat=42.6, lon=-92.4),
        lonaxis_range=[-104.4, -80.3],
        lataxis_range=[36.7, 49.5],
        bgcolor=BACKGROUND,
        showlakes=True,
        lakecolor=BACKGROUND,
        showland=False,
        showocean=False,
        showcountries=False,
        showcoastlines=False,
        showframe=False,
        fitbounds="locations",
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=16), x=0.02, xanchor="left"),
        paper_bgcolor=BACKGROUND,
        plot_bgcolor=BACKGROUND,
        margin=dict(l=4, r=4, t=44, b=4),
        height=620,
        font=dict(color="#E7F0E8"),
    )
    return fig
