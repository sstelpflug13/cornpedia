"""One line on one page, to print or save as a PDF."""

from __future__ import annotations

import html
import sqlite3
from typing import List, Optional

from cornpedia.analysis.measured import DISEASE, Measured
from cornpedia.config import AS_OF
from cornpedia.maturity import approximate, best, short
from cornpedia.patent_facts import facts_of
from cornpedia.queries import commercial_crosses, founder_share, protection_for, unique_parents
from cornpedia.viz.colours import paint
from cornpedia.viz.family_tree import group_class

GROUP = {"ft-ss": "Stiff Stalk", "ft-iodent": "Iodent", "ft-nss": "Non-Stiff Stalk", "": "Group unknown"}
STATUS = {
    "on-patent": "Patent in force", "on-pvp": "Certificate in force",
    "pending-pvp": "Certificate pending", "off-patent": "Every patent on file has ended",
    "ex-pvp": "Certificate ended", "never-protected": "Public line, never protected",
    "no-record": "No patent or certificate on file",
}
FEW = 8  # traits, partners and records that fit on the page


def _text(value) -> str:
    return html.escape(str(value)) if value not in (None, "") else ""


def _branch(conn: sqlite3.Connection, inbred_id: Optional[int], name: str, generations: int) -> str:
    """A line with its parents to the right of it."""
    parents = unique_parents(conn, inbred_id) if inbred_id and generations else []
    inner = "".join(
        _branch(conn, p.get("parent_id") or p.get("id"), p.get("display_name") or p.get("parent_name") or "Unknown",
                generations - 1)
        for p in parents[:4]
    )
    return '<li><b>{}</b>{}</li>'.format(_text(name), "<ul>{}</ul>".format(inner) if inner else "")


def _rows(rows: List[tuple]) -> str:
    return "".join("<tr>{}</tr>".format("".join("<td>{}</td>".format(c) for c in row)) for row in rows)


def card_html(conn: sqlite3.Connection, line: dict, measured: Measured) -> str:
    iid, group = line["id"], group_class(line.get("pool"), line.get("heterotic_primary"))
    traits = [t for found in measured.profile(iid).values() for t in found]
    trait_rows = [
        ("Relative maturity", "{} days{}".format(_text(short(line)), ", " + best(line)[1].lower() if approximate(line) else ""))
    ] if best(line)[0] else []
    trait_rows += [
        (_text(t["name"]), "{:g} {}".format(round(t["value"], 1), "of 9" if t["code"] in DISEASE else t["unit"]))
        for t in traits[:FEW - len(trait_rows)]
    ]
    shares = founder_share(conn, iid).head(6).to_dict("records")
    known = sum(s["contribution"] for s in shares)
    bars = "".join(
        '<div class="bar"><span>{}</span><i style="width:{:.1f}%"></i><span>{:.0%}</span></div>'.format(
            _text(s["founder"]), 100 * s["contribution"] / shares[0]["contribution"], s["contribution"]) for s in shares)
    if shares and known < 0.98:
        bars += '<p class="note">The other {:.0%} is smaller founders or has no published source.</p>'.format(1 - known)
    crosses = commercial_crosses(conn, iid)
    partners = [
        (_text(r["display_name"]), "{} hybrid{}".format(r["n_hybrids"], "" if r["n_hybrids"] == 1 else "s"))
        for r in crosses.head(FEW).to_dict("records")
    ]
    records = [
        ("Patent" if r["kind"] == "patent" else "Certificate", _text(r["number"] or r["application_no"]),
         "ends {}".format(_text(r["expiration_date"] or r["term_expiration_date"]))
         if r["expiration_date"] or r["term_expiration_date"] else "no end date on file")
        for r in protection_for(conn, iid).head(6).to_dict("records")
    ]

    printed = "".join(
        '<p class="note">US {}. {}</p>'.format(_text(p["number"]), ". ".join(filter(None, (
            "Accession no. " + _text(p["accession"]) if p["accession"] else "",
            "Issued " + _text(p["issued"]) if p["issued"] else "",
            "Inventors: " + _text(", ".join(p["inventors"])) if p["inventors"] else ""))) or "Nothing more on file")
        for p in facts_of(conn, [iid]).get(iid, []))

    def block(title: str, body: str, empty: str) -> str:
        return "<section><h2>{}</h2>{}</section>".format(title, body or '<p class="note">{}</p>'.format(empty))

    def table(rows):
        return "<table>{}</table>".format(_rows(rows)) if rows else ""

    totals = "".join("<div><b>{:,}</b>{}</div>".format(line.get(k) or 0, label) for k, label in (
        ("n_patented_progeny", "patented progeny"), ("n_patented_descendants", "patented descendants"),
        ("n_commercial_hybrids", "hybrids"), ("n_patented_hybrids", "patented hybrids")))
    return paint(_PAGE).format(
        name=_text(line["display_name"]), klass=group or "ft-none",
        facts=" · ".join(filter(None, (GROUP[group], _text(line.get("germplasm_origin")),
                                       STATUS.get(line.get("protection_status"), "")))),
        pedigree="As published: {}".format(_text(line["pedigree_raw"])) if line.get("pedigree_raw")
        else "No pedigree is on file.",
        totals=totals,
        tree='<ul class="tree">{}</ul>'.format(_branch(conn, iid, line["display_name"], 3)),
        traits=block("Measured", table(trait_rows), "Nothing measured is on file."),
        founders=block("Founders", bars, "No path to a founder has been published."),
        partners=block("Crossed with most", table(partners), "No hybrids are on file."),
        records=block("Protection", table(records) + printed, "No patent or certificate is on file. That does not mean it is free to use."),
        date="{:%B} {}, {}".format(AS_OF, AS_OF.day, AS_OF.year),
    )


_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{name}, Cornpedia</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;600&family=Young+Serif&display=swap">
<style>
:root{{color-scheme:dark;--ink:#f5efe3;--soft:#b4aca0;--line:#322e38;--card:#15131a;--g:#968d82}}
*{{box-sizing:border-box}}
body{{margin:0;font:15px/1.45 Figtree,system-ui,sans-serif;color:var(--ink);background:#0b0a0f}}
main{{max-width:820px;margin:0 auto;padding:30px 34px;background:var(--card);border-radius:14px}}
.ft-ss{{--g:@SS@}}.ft-iodent{{--g:@IODENT@}}.ft-nss{{--g:@NSS@}}
h1,h2,.tot b{{font-family:"Young Serif",Georgia,serif;font-weight:400;font-variant-numeric:lining-nums;margin:0}}
h1{{font-size:42px;line-height:1.1;border-left:8px solid var(--g);padding-left:14px}}h2{{font-size:19px;margin-bottom:6px}}
p{{margin:8px 0 0}}.note,.foot{{color:var(--soft);font-size:14px}}
.tot{{display:flex;flex-wrap:wrap;gap:8px 34px;margin:18px 0;color:var(--soft)}}.tot b{{display:block;font-size:27px;line-height:1.15;color:var(--ink)}}
.cols{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:22px 34px;margin-top:20px}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}td{{padding:4px 0;border-bottom:1px solid var(--line)}}td:last-child{{text-align:right}}
.tree,.tree ul{{list-style:none;margin:0;padding:0}}.tree{{overflow-x:auto}}
.tree li{{display:flex;align-items:center;gap:0}}.tree ul{{border-left:2px solid var(--line);margin-left:12px;padding-left:12px}}
.tree b{{font-weight:400;min-width:92px;padding:3px 0;white-space:nowrap}}.tree>li>b{{font-weight:600}}
.bar{{display:grid;grid-template-columns:84px 1fr 44px;align-items:center;gap:8px;padding:3px 0}}.bar i{{height:10px;border-radius:3px;background:var(--soft);min-width:2px}}.bar span:last-child{{text-align:right}}
.foot{{border-top:1px solid var(--line);padding-top:12px;margin-top:22px}}
button{{display:block;margin:0 auto 14px;font:600 15px Figtree,sans-serif;min-height:42px;padding:0 20px;border:0;border-radius:99px;background:#f0c23c;color:#17141c;cursor:pointer}}
button:focus-visible{{outline:3px solid #5b9ee6;outline-offset:2px}}
@media(max-width:520px){{main{{padding:22px 18px}}.tree b{{min-width:74px}}.tree ul{{margin-left:6px;padding-left:8px}}}}
@page{{margin:12mm}}
@media print{{:root{{color-scheme:light;--ink:#1d1a16;--soft:#5d564c;--line:#d8d2c6;--card:#fff}}body{{background:#fff;font-size:12.5px}}main{{padding:0;max-width:none}}button{{display:none}}
.cols{{display:block;columns:2;column-gap:28px;margin-top:14px}}.cols section{{break-inside:avoid;margin-bottom:14px}}.tot,.foot{{margin:12px 0}}h1,.bar i{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}}}
</style></head><body><button type="button" id="p">Print or save as PDF</button><main class="{klass}">
<h1>{name}</h1><p>{facts}</p><p class="note">{pedigree}</p><div class="tot">{totals}</div>
<section><h2>Pedigree</h2>{tree}</section><div class="cols">{traits}{founders}{partners}{records}</div>
<p class="foot">Cornpedia, from records on file as of {date}. Shares are expected from pedigrees, not measured. This is not legal advice.</p>
</main><script>document.getElementById("p").addEventListener("click",()=>window.print())</script></body></html>"""
