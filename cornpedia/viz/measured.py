"""A line's measured traits, each placed on the range of every line on file."""

from __future__ import annotations

import html
from typing import Dict, List

_RANKED_FROM = 30  # with fewer lines a rank says little


def _link(record: dict) -> str:
    ref = html.escape(str(record["ref"] or ""))
    if record["kind"] == "patent" and ref.startswith("US"):
        return '<a href="https://patents.google.com/patent/{}" target="_blank" rel="noopener">{}</a>'.format(ref, ref)
    return "PVP " + ref.removeprefix("PVP") if record["kind"] == "pvp" else "Patent " + ref


def _value(record: dict, places: int = 1) -> str:
    return "{:g}{}".format(round(record["value"], places), " " + record["unit"] if record["unit"] else "")


def _printed(record: dict) -> str:
    """The number as its document prints it, where the value shown was converted from it."""
    was = record.get("printed")
    if not was:
        return ""
    return "{:g} from planting{}".format(was["value"], ", start worked out" if was["worked_out"] else "")


def _strip(record: dict) -> str:
    low, high = record["p5"], record["p95"]
    span = (high - low) or 1

    def at(value):
        return 2 + 94 * min(1.02, max(-0.02, (value - low) / span))

    return (
        '<span class="ms-track" role="img" aria-label="Middle of all lines: {:g}">'
        '<u style="left:2%;width:94%"></u><s style="left:{:.1f}%"></s><b style="left:{:.1f}%"></b></span>'
    ).format(round(record["median"], 1), at(record["median"]), at(record["value"]))


def _rank(record: dict) -> str:
    if record["n_lines"] < _RANKED_FROM:
        return "Only {} lines have this".format(record["n_lines"])
    return "Higher than {:.0%} of {:,} lines".format(record["percentile"], record["n_lines"])


def _rating(record: dict) -> str:
    filled = int(round(record["value"]))
    return '<span class="ms-nine" aria-hidden="true">{}</span>'.format(
        "".join('<i class="on"></i>' if i < filled else "<i></i>" for i in range(9))
    )


def _other(record: dict) -> str:
    """What the line's other document says, where it does not agree with the value above."""
    other = record.get("other")
    if not other:
        return ""
    flag = '<b class="ms-far">Far apart</b>' if other["far_apart"] else ""
    was = " ({})".format(_printed(other)) if other.get("printed") else ""
    return '<span class="ms-other">{} gives {}{}{}</span>'.format(_link(other), _value(other), was, flag)


def measured_html(profile: Dict[str, List[dict]]) -> str:
    parts = []
    for title, records in profile.items():
        ratings = title.startswith("Disease")
        rows = "".join(
            '<div class="ms-row"><span class="ms-name">{}</span><span class="ms-value">{}</span>{}'
            '<span class="ms-note">{}</span><span class="ms-src">{}</span>{}{}</div>'.format(
                html.escape(r["name"]), "{:g} of 9".format(r["value"]) if ratings else _value(r),
                _rating(r) if ratings else _strip(r), _rank(r), _link(r),
                '<span class="ms-other">Printed as {}</span>'.format(_printed(r)) if r.get("printed") else "", _other(r),
            )
            for r in records
        )
        parts.append("<h3>{}</h3>{}".format(html.escape(title), rows))
    return '<div class="ms">{}</div>'.format("".join(parts))


def hybrids_html(records: List[dict], signed: bool = False) -> str:
    return '<div class="ms">{}</div>'.format("".join(
        '<div class="ms-row ms-plain"><span class="ms-name">{}</span><span class="ms-value">{}{}</span>'
        '<span class="ms-note">{}</span><span class="ms-src">{}</span></div>'.format(
            html.escape(r["name"]), "+" if signed and r["value"] > 0 else "",
            _value(r, 2 if signed else 1), html.escape(r.get("against") or ""), _link(r))
        for r in records
    ))


def place(r: dict) -> str:
    """Where a line stands among its company's lines, in words."""
    if r["above"] is None:
        return "One hybrid only, so not ranked"
    if not 0.005 <= r["above"] < 0.995:
        return "Among the {} of {:,} {} lines".format("highest" if r["above"] > 0.5 else "lowest", r["of"], r["family"])
    return "Higher than {:.0%} of {:,} {} lines".format(r["above"], r["of"], r["family"])


def ability_html(sections: Dict[str, List[dict]]) -> str:
    """What a line brings to its hybrids, beside the company's other lines."""
    def source(r: dict) -> str:
        if r["error"] is None:
            return "{:,} plots".format(r["comparisons"]) if r["comparisons"] else ""
        return "± {:g}".format(round(r["error"], 1))

    return '<div class="ms">{}</div>'.format("".join("<h3>{}</h3>{}".format(html.escape(title), "".join(
        '<div class="ms-row"><span class="ms-name">{}</span><span class="ms-value">{}{}</span>{}'
        '<span class="ms-note">{}</span><span class="ms-src">{}</span></div>'.format(
            html.escape(r["name"]), "+" if r["value"] > 0 else "", _value(r), _strip(r), place(r), source(r))
        for r in records)) for title, records in sections.items()))
