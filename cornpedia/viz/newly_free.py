"""The timeline of lines whose last protection has ended or will end."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from cornpedia.config import AS_OF
from cornpedia.maturity import short
from cornpedia.viz.colours import paint
from cornpedia.viz.family_tree import group_class

_TEMPLATE = Path(__file__).with_name("newly_free.html")
_GROUP = {"ft-ss": 0, "ft-iodent": 1, "ft-nss": 2, "": 3}


def newly_free_html(lines: pd.DataFrame, today=AS_OF) -> str:
    """``lines`` is the table from ``free_dates``."""
    data = {"today": today.isoformat(), "lines": [
        {
            "n": r["display_name"], "s": r["slug"], "e": r["ends"], "c": r["company"] or "",
            "g": _GROUP[group_class(r["pool"], r["heterotic_primary"])],
            "p": int(r["n_patented_progeny"] or 0), "h": int(r["n_commercial_hybrids"] or 0),
            "r": short(r) if pd.notna(r["rm"]) else "",
        }
        for r in lines.to_dict("records")
    ]}
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return paint(_TEMPLATE.read_text(encoding="utf-8")).replace("/*DATA*/null", payload)
