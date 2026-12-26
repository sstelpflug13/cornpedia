from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import html

import pandas as pd
import streamlit as st

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import cached_catalog, cached_hybrid_origins, require_conn
from cornpedia.patent_facts import facts_html, facts_of
from cornpedia.queries import commercial_crosses, descendants, get_inbred, inbred_catalog
from cornpedia.viz.family_tree import (
    build_ancestor_tree,
    build_descendant_tree,
    mark_hybrid_shares,
    partner_strip_html,
    render_zoomable_tree,
)

PAGE = "4_Pedigree_Explorer"
TRAIL = "from"  # query parameter holding the lines visited before this one
VIEWS = {
    "ancestors": "Ancestors",
    "descendants": "Descendants",
    "hybrid": "Lines out of a hybrid",
}

theme.apply("Family trees · Cornpedia")
conn = require_conn()

st.title("Family trees")

def _qp(key):
    value = st.query_params.get(key)
    if isinstance(value, list):
        value = value[0] if value else None
    return value or None


def _on_view():
    st.query_params["view"] = st.session_state["ft_view"]


st.session_state["ft_view"] = _qp("view") if _qp("view") in VIEWS else "ancestors"
view = st.radio(
    "View", list(VIEWS), format_func=VIEWS.get, key="ft_view", on_change=_on_view,
    horizontal=True, label_visibility="collapsed",
)
origins = cached_hybrid_origins()


def _line_table(rows, extra):
    """Shared table of lines: ``extra`` maps column name -> function of a row."""
    data = [
        {
            "Line": r["display_name"],
            "Company": r.get("firm") or r.get("germplasm_origin"),
            **{name: fn(r) for name, fn in extra.items()},
            "Pool": r["pool"],
            "Status": r["protection_status"],
            "Pedigree": r["pedigree_raw"],
            "Tree": "?slug={}&view=ancestors".format(r["slug"]),
        }
        for r in rows
    ]
    st.dataframe(
        pd.DataFrame(data),
        hide_index=True,
        width="stretch",
        column_config={
            "Hybrid share": st.column_config.NumberColumn(format="%.1f%%"),
            "Tree": st.column_config.LinkColumn(display_text="open"),
        },
    )


def _hybrid_view():
    st.caption(
        "Other companies’ lines whose published pedigree, or an ancestor’s, names this "
        "Pioneer hybrid. Shares are expected from the pedigree, not measured, and are lower "
        "bounds because an unknown parent counts as zero."
    )
    counts = dict(origins.hybrids())
    codes = list(counts)

    def _on_hybrid():
        st.query_params["source"] = st.session_state["ft_hybrid"]

    st.session_state["ft_hybrid"] = _qp("source") if _qp("source") in counts else codes[0]
    code = st.selectbox(
        "Pioneer hybrid", codes, key="ft_hybrid", on_change=_on_hybrid,
        format_func=lambda c: "{}  ·  {} lines".format(c, counts[c]),
    )
    rows = origins.lines_from(code)
    direct = [r for r in rows if r["direct"]]
    cols = st.columns(3)
    cols[0].metric("Lines that trace to it", len(rows))
    cols[1].metric("Name it as a parent", len(direct))
    cols[2].metric("Companies naming it", len({r["firm"] for r in direct}))
    _line_table(rows, {
        "First filed": lambda r: r["first_filed"],
        "Names it": lambda r: r["direct"],
        "Hybrid share": lambda r: 100 * r["share"],
        "Comes in through": lambda r: ", ".join(r["entries"]),
    })


if view == "hybrid":
    _hybrid_view()
    theme.disclaimer()
    st.stop()

st.caption(
    "Click any name to open that line’s tree. A dashed line is a curated link that the "
    "published pedigree does not state; hover over the name to read why. A yellow percentage is the "
    "expected share from Pioneer commercial hybrids. "
    "PXXXX Selection = female of that Pioneer hybrid as a direct parent "
    "(exceptions: P3737 = ½ PHG29 + ½ PHG47, P3751 = ½ PHP02 + ½ PHG47)."
)

cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
if cat.empty:
    st.info("Catalog is empty.")
    st.stop()

names = cat["display_name"].tolist()
slug_of = dict(zip(cat["display_name"], cat["slug"]))
name_of = dict(zip(cat["slug"], cat["display_name"]))

qp_slug = _qp("slug")
qp_cross = _qp("cross")
# Clicking a card reloads the page, so the way back lives in the URL.
trail = [t for t in (_qp(TRAIL) or "").split(",") if t]

rec = get_inbred(conn, qp_slug) if qp_slug else None
if qp_slug and rec is None:
    st.warning("No line called {} is on file. Another line is shown below.".format(theme.plain(qp_slug)))
if rec is None:
    for prefer in ("I294213", "90DJD28", "B73", names[0]):
        if prefer in slug_of:
            rec = get_inbred(conn, slug_of[prefer])
            break
if rec is None:
    st.error("Line not found.")
    st.stop()

if rec["display_name"] in slug_of:
    st.session_state["ft_line"] = rec["display_name"]
elif "ft_line" not in st.session_state:
    st.session_state["ft_line"] = names[0]


def _open(slug):
    st.query_params[TRAIL] = ",".join((trail + [rec["slug"]])[-20:])
    st.query_params["slug"] = slug
    st.query_params.pop("cross", None)


def _on_ft_pick():
    name = st.session_state.get("ft_line")
    slug = slug_of.get(name)
    if slug:
        _open(slug)


top = st.columns([3, 1, 1])
with top[0]:
    st.selectbox("Line", names, key="ft_line", on_change=_on_ft_pick)
with top[1]:
    if view == "ancestors":
        depth = st.slider("Generations back", 2, 8, 5)
    else:
        depth = st.slider("Generations forward", 1, 4, 1)
with top[2]:
    if st.button("Back", disabled=not trail):
        st.query_params["slug"] = trail[-1]
        st.query_params[TRAIL] = ",".join(trail[:-1])
        st.query_params.pop("cross", None)
        st.rerun()

focus_slug = rec["slug"]

badges = theme.badge(rec.get("protection_status") or "no-record")
if rec.get("pool"):
    badges += " " + theme.badge(rec["pool"])
st.markdown("<h2>{}  {}</h2>".format(html.escape(rec["display_name"]), badges), unsafe_allow_html=True)
if rec.get("pedigree_raw"):
    st.code(rec["pedigree_raw"], language=None)
patents = facts_of(conn, [rec["id"]]).get(rec["id"], [])
if patents:
    with st.expander("Patent, accession number and inventors"):
        st.markdown(facts_html(patents), unsafe_allow_html=True)



def _draw(tree, height, descend=False):
    mark_hybrid_shares(tree, origins.share)
    render_zoomable_tree(
        tree, query_key="slug", height=height, descend=descend, trail_key=TRAIL
    )


def _link(line_id):
    line = origins.lines[line_id]
    return "[{}](?slug={})".format(html.escape(line["display_name"]), line["slug"])


def _origin_panel():
    found = origins.origins(rec["id"])
    st.markdown("**Pioneer commercial hybrids in this pedigree**")
    if not found:
        st.caption("No published pedigree in this line’s ancestry names one.")
        return
    st.caption(
        "Together an expected {:.0%} of this line, from published pedigrees only. Unknown "
        "parents count as zero, so this is a lower bound.".format(origins.share(rec["id"]))
    )
    lines = ["| Hybrid | Share | Route from this line |", "|---|---|---|"]
    for o in found:
        route = " ← ".join([_link(i) for i in o.path] + [o.hybrid])
        lines.append("| [{0}](?view=hybrid&source={0}) | {1:.1%} | {2} |".format(
            o.hybrid, o.share, route))
    st.markdown("\n".join(lines))


if view == "descendants":
    rows = descendants(conn, rec["id"])
    if not rows:
        st.info("No line in Cornpedia has {} in its pedigree.".format(rec["display_name"]))
    else:
        tree = build_descendant_tree(conn, rec, max_depth=depth)
        _draw(tree, 640, descend=True)
        st.markdown("**All {} descendants**".format(len(rows)))
        st.caption("Generation is the shortest route from {}.".format(rec["display_name"]))
        _line_table(rows, {
            "Generation": lambda r: r["generation"],
            "Commercial hybrids": lambda r: r["n_commercial_hybrids"],
            "Hybrid share": lambda r: 100 * origins.share(r["id"]),
        })
    theme.disclaimer()
    st.stop()

_draw(build_ancestor_tree(conn, rec, max_depth=depth), 820)
_origin_panel()

st.markdown("**Commercial hybrids · opposite heterotic pool**")
st.caption("G2F tester crosses excluded. Click a partner to drop its parentage tree under this one.")
crosses = commercial_crosses(conn, rec["id"])
cross_rows = crosses.head(24).to_dict("records") if not crosses.empty else []
st.markdown(
    partner_strip_html(
        cross_rows, selected=qp_cross, focus_slug=focus_slug, page=PAGE
    ),
    unsafe_allow_html=True,
)

if qp_cross:
    partner = get_inbred(conn, qp_cross)
    if partner:
        pb = theme.badge(partner.get("protection_status") or "no-record")
        if partner.get("pool"):
            pb += " " + theme.badge(partner["pool"])
        st.markdown(
            "<h3>Cross partner  {}  {}</h3>".format(html.escape(partner["display_name"]), pb),
            unsafe_allow_html=True,
        )
        if partner.get("pedigree_raw"):
            st.code(partner["pedigree_raw"], language=None)
        _draw(build_ancestor_tree(conn, partner, max_depth=depth), 640)
        if st.button("Open {} as the focus".format(partner["display_name"])):
            _open(partner["slug"])
            st.rerun()

theme.disclaimer()
