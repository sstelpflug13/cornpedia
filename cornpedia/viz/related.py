"""How two lines are related, drawn as one row per shared ancestor."""

from __future__ import annotations

import html
from typing import Dict

from cornpedia.analysis.related import Relationship, SharedAncestor
from cornpedia.viz.family_tree import group_class

_SHOWN = 8


def _share(value: float) -> str:
    return "{:.0%}".format(value) if value >= 0.01 else "under 1%"


def _card(line: dict, extra: str = "", big: bool = False) -> str:
    return '<a class="rel-card {} {}" href="/Dossier?slug={}" target="_self"><b>{}</b>{}</a>'.format(
        group_class(line.get("pool"), line.get("heterotic_primary")), "rel-key" if big else "",
        html.escape(line.get("slug") or "", quote=True), html.escape(line["display_name"]),
        "<span>{}</span>".format(html.escape(extra)) if extra else "",
    )


def _row(shared: SharedAncestor, lines: Dict[int, dict]) -> str:
    a, b = lines[shared.path_a[0]], lines[shared.path_b[0]]
    left = "".join(_card(lines[i]) + "<i></i>" for i in shared.path_a[:-1])
    right = "".join("<i></i>" + _card(lines[i]) for i in reversed(shared.path_b[:-1]))
    note = "{} of {}, {} of {}".format(
        _share(shared.share_a), a["display_name"], _share(shared.share_b), b["display_name"]
    )
    middle = _card(lines[shared.line_id], note, big=True)
    return (
        '<div class="rel-row"><div class="rel-side rel-left">{}</div>{}'
        '<div class="rel-side">{}</div></div>'.format(left, middle, right)
    )


def relationship_html(rel: Relationship, lines: Dict[int, dict]) -> str:
    return '<div class="rel">{}</div>'.format(
        "".join(_row(s, lines) for s in rel.shared[:_SHOWN])
    )
