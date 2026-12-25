"""Small tables for a line's family and look-alikes."""

from __future__ import annotations

import html
from typing import Dict, List


_PLACES = {"Between": "between its parents", "Near": "close to one parent"}


def _number(value: float, unit: str, signed: bool = False) -> str:
    places = 1 if abs(value) >= 1 else 2
    text = "{:+.{p}f}".format(value, p=places) if signed else "{:.{p}f}".format(value, p=places)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text + (" " + unit if unit else "")


def _link(line: Dict) -> str:
    return '<a href="/Dossier?slug={}" target="_self">{}</a>'.format(
        html.escape(line["slug"], quote=True), html.escape(line["display_name"]))


def _table(heads: List[str], rows: List[List[str]]) -> str:
    return '<div class="cmp-wrap"><table class="cmp cmp-small"><thead><tr>{}</tr></thead><tbody>{}</tbody></table></div>'.format(
        "".join("<th>{}</th>".format(h) for h in heads),
        "".join("<tr><th>{}</th>{}</tr>".format(row[0], "".join("<td>{}</td>".format(c) for c in row[1:])) for row in rows),
    )


def parents_html(line: Dict, female: Dict, male: Dict, records: List[dict]) -> str:
    return _table(
        ["", html.escape(line["display_name"]), _link(female), _link(male), "The line is"],
        [[html.escape(r["name"]), "<b>{}</b>".format(_number(r["value"], r["unit"])),
          _number(r["female"], r["unit"]), _number(r["male"], r["unit"]),
          _PLACES.get(r["place"]) or "<b>{}{}</b>".format("" if r["code"] == "maturity_rm" else "well ", r["place"].lower())] for r in records],
    )


def passes_on_html(records: List[dict]) -> str:
    clear = [r for r in records if r["clear"]]
    rest = [r["name"].lower() for r in records if not r["clear"]]
    table = _table(
        ["", "Its progeny, on average", "Measured progeny"],
        [[html.escape(r["name"]), "<b>{}</b>".format(_number(r["shift"], r["unit"], signed=True)), str(r["n"])]
         for r in clear],
    ) if clear else ""
    return table + ('<p>No clear difference in {}.</p>'.format(html.escape(", ".join(rest))) if rest else "")


def similar_html(found: List[dict], badge) -> str:
    return _table(
        ["", "Protection", "RM", "Closer than", "Traits compared", "Widest gap"],
        [[_link(r["line"]), badge(r["line"]["protection_status"]), "{:g}".format(r["line"]["maturity_rm"]),
          "{:.0f}% of lines".format(min(99, int(100 * r["nearer_than"]))), str(r["shared"]),
          "{} {}".format(html.escape(r["trait"].name), _number(r["difference"], r["trait"].unit, signed=True))]
         for r in found],
    )
