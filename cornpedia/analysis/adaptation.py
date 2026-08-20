"""RM-zone adaptation — not G2F yield H.

County CRM is a latitude gradient across the Pioneer 12-state belt.
East / west of I-35 (~93.6°W) is gated by greensnap, Goss's wilt, and
ear-length (flex proxy). Hybrid CRM is the line's own RM, else the
min–max of hybrids it actually made.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

import pandas as pd

from cornpedia.config import GEO
from cornpedia.names import parse_hybrid_rm
from cornpedia.viz.map import PIONEER_BELT, STATE_ABBR, belt_counties, county_choropleth

I35_LON = -93.6  # I-35 corridor (Des Moines)


@lru_cache(maxsize=1)
def county_centroids() -> pd.DataFrame:
    path = GEO / "us-counties-fips.json"
    if not path.exists():
        return pd.DataFrame(columns=["fips", "lat", "lon", "state"])
    raw = json.loads(path.read_text())
    rows = []
    for feat in raw.get("features", []):
        props = feat.get("properties") or {}
        st = str(props.get("STATE") or "").zfill(2)
        if st not in PIONEER_BELT:
            continue
        county = str(props.get("COUNTY") or "").zfill(3)
        fips = st + county
        geom = feat.get("geometry") or {}
        lats, lons = [], []
        coords = geom.get("coordinates") or []

        def walk(obj):
            if not obj:
                return
            if isinstance(obj[0], (int, float)) and len(obj) >= 2:
                lons.append(float(obj[0]))
                lats.append(float(obj[1]))
                return
            for child in obj:
                walk(child)

        walk(coords)
        if not lats:
            continue
        rows.append(
            {
                "fips": fips,
                "lat": sum(lats) / len(lats),
                "lon": sum(lons) / len(lons),
                "state": STATE_ABBR.get(st, st),
                "name": "{}, {}".format(props.get("NAME") or fips, STATE_ABBR.get(st, st)),
            }
        )
    return pd.DataFrame(rows)


def lat_to_crm(lat: float) -> float:
    """Typical CRM by latitude: ~75 at 49°N, ~118 at 37°N."""
    return max(75.0, min(125.0, 118.0 - (float(lat) - 37.0) * (43.0 / 12.0)))


def hybrid_crm(line_rm, rm_min, rm_max) -> Optional[float]:
    vals = [parse_hybrid_rm(x) for x in (rm_min, rm_max, line_rm)]
    nums = [v for v in vals if v is not None]
    if not nums:
        return None
    return sum(nums) / len(nums)


def line_traits(conn, inbred_id: int) -> Dict[str, float]:
    out = {}
    for r in conn.execute(
        """
        SELECT trait_code, AVG(value_num) AS val
        FROM traits WHERE inbred_id=? AND value_num IS NOT NULL
        GROUP BY 1
        """,
        (inbred_id,),
    ):
        out[r["trait_code"]] = float(r["val"])
    return out


def midparent(a: Dict[str, float], b: Dict[str, float], code: str) -> Optional[float]:
    va, vb = a.get(code), b.get(code)
    if va is None and vb is None:
        return None
    if va is None:
        return vb
    if vb is None:
        return va
    return 0.5 * (va + vb)


def east_west_flags(female_t: dict, male_t: dict) -> Tuple[float, List[str]]:
    """Return (west_penalty 0–1, notes). High snap / Goss's / short ear punish west of I-35."""
    notes = []
    penalty = 0.0
    snap = midparent(female_t, male_t, "brittle_snap")
    if snap is None:
        snap = midparent(female_t, male_t, "green_snap")
    if snap is not None and snap >= 8:
        penalty += 0.45
        notes.append("greensnap/brittle {:.1f} — west of I-35 is risky".format(snap))
    goss = midparent(female_t, male_t, "goss_wilt")
    if goss is not None and goss >= 5:
        penalty += 0.35
        notes.append("Goss's wilt {:.1f} — west of I-35 is risky".format(goss))
    ear = midparent(female_t, male_t, "ear_length")
    if ear is not None and ear >= 17:
        notes.append("ear length {:.1f} cm — flex proxy, helps west".format(ear))
        penalty = max(0.0, penalty - 0.12)
    elif ear is not None and ear <= 13:
        notes.append("short ear {:.1f} cm — little flex west".format(ear))
        penalty += 0.08
    return min(1.0, penalty), notes


def predict_rm_surface(conn, female_id: int, male_id: int) -> Tuple[pd.DataFrame, dict]:
    """County fitness: 1 = county CRM matches the hybrid CRM, faded west if traits say so."""
    cents = county_centroids()
    if cents.empty:
        return pd.DataFrame(), {"method": "no-geo", "hybrid_rm": None, "notes": []}

    def _rm(iid):
        row = conn.execute(
            "SELECT maturity_rm FROM inbreds WHERE id=?", (iid,)
        ).fetchone()
        return float(row["maturity_rm"]) if row and row["maturity_rm"] is not None else None

    def _span(iid):
        rows = conn.execute(
            """
            SELECT maturity_raw FROM hybrids
            WHERE female_id=? OR male_id=?
            """,
            (iid, iid),
        ).fetchall()
        nums = [parse_hybrid_rm(r["maturity_raw"] if hasattr(r, "keys") else r[0]) for r in rows]
        nums = [n for n in nums if n is not None]
        if not nums:
            return None, None
        return min(nums), max(nums)

    fmin, fmax = _span(female_id)
    mmin, mmax = _span(male_id)
    frm, mrm = _rm(female_id), _rm(male_id)
    crm = hybrid_crm(frm if frm is not None else mrm, fmin if fmin is not None else mmin, fmax if fmax is not None else mmax)
    if crm is None:
        crm = 105.0
    ft = line_traits(conn, female_id)
    mt = line_traits(conn, male_id)
    west_pen, notes = east_west_flags(ft, mt)
    span = []
    for v in (fmin, fmax, mmin, mmax, frm, mrm):
        if v is not None:
            span.append(v)
    rm_lo = min(span) if span else crm - 4
    rm_hi = max(span) if span else crm + 4

    rows = []
    for rec in cents.to_dict("records"):
        target = lat_to_crm(rec["lat"])
        # triangular nick around hybrid CRM; extra credit if county is inside the line's commercial RM span
        dist = abs(target - crm)
        fit = max(0.0, 1.0 - dist / 14.0)
        if rm_lo <= target <= rm_hi:
            fit = min(1.0, fit + 0.12)
        west = rec["lon"] <= I35_LON
        if west and west_pen:
            fit *= 1.0 - 0.65 * west_pen
        rows.append(
            {
                "env_key": rec["fips"],
                "env_name": rec["name"],
                "state": rec["state"],
                "predicted_value": round(fit * 100.0, 1),
                "confidence": 0.55 if span else 0.35,
                "county_rm": round(target, 1),
                "west": west,
            }
        )
    df = pd.DataFrame(rows)
    meta = {
        "method": "rm-zone + I-35 trait gate",
        "hybrid_rm": round(crm, 1),
        "rm_span": (round(rm_lo, 1), round(rm_hi, 1)),
        "notes": notes,
        "west_penalty": west_pen,
        "n_states": int(df["state"].nunique()) if not df.empty else 0,
    }
    return df, meta
