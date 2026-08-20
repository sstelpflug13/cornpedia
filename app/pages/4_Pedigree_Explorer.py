from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from app import theme
from app.dbconn import require_conn
from app.dbconn import cached_catalog
from cornpedia.queries import commercial_crosses, get_inbred, inbred_catalog
from cornpedia.viz.family_tree import build_ancestor_tree, partner_strip_html, render_zoomable_tree

theme.apply("Family Tree · Cornpedia")
conn = require_conn()

theme.kicker("family tree  ·  ancestry + commercial crosses")
st.title("Pedigree family tree")
st.caption(
    "Click any parent to open that line’s tree. Opposite-pool commercial hybrids "
    "are below — click one to see its parentage without leaving this cross. "
    "PXXXX Selection = female of that Pioneer hybrid as a direct parent "
    "(P3737 is the exception: ½ PHP02 + ½ PHG47)."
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

qp_slug = st.query_params.get("slug")
qp_cross = st.query_params.get("cross")
if isinstance(qp_slug, list):
    qp_slug = qp_slug[0] if qp_slug else None
if isinstance(qp_cross, list):
    qp_cross = qp_cross[0] if qp_cross else None
if "ft_hist" not in st.session_state:
    st.session_state.ft_hist = []

rec = get_inbred(conn, qp_slug) if qp_slug else None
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


def _on_ft_pick():
    name = st.session_state.get("ft_line")
    slug = slug_of.get(name)
    if slug:
        st.query_params["slug"] = slug
        st.query_params.pop("cross", None)


top = st.columns([3, 1, 1])
with top[0]:
    st.selectbox("Line", names, key="ft_line", on_change=_on_ft_pick)
with top[1]:
    depth = st.slider("Generations back", 2, 8, 5)
with top[2]:
    if st.button("Back") and st.session_state.ft_hist:
        prev = st.session_state.ft_hist.pop()
        st.query_params["slug"] = prev
        st.query_params.pop("cross", None)
        st.rerun()

focus_slug = rec["slug"]
if qp_slug and qp_slug != focus_slug and qp_slug not in st.session_state.ft_hist:
    st.session_state.ft_hist.append(qp_slug)

badges = theme.badge(rec.get("protection_status") or "never-protected")
if rec.get("pool"):
    badges += " " + theme.badge(rec["pool"])
st.markdown("<h2>{}  {}</h2>".format(rec["display_name"], badges), unsafe_allow_html=True)
if rec.get("pedigree_raw"):
    st.code(rec["pedigree_raw"], language=None)

root = build_ancestor_tree(conn, rec, max_depth=depth)
render_zoomable_tree(root, query_key="slug", page="4_Pedigree_Explorer", height=820)

st.markdown("**Commercial hybrids · opposite heterotic pool**")
st.caption("G2F tester crosses excluded. Click a partner to drop its parentage tree under this one.")
crosses = commercial_crosses(conn, rec["id"])
cross_rows = crosses.head(24).to_dict("records") if not crosses.empty else []
st.markdown(
    partner_strip_html(
        cross_rows, selected=qp_cross, focus_slug=focus_slug, page="4_Pedigree_Explorer"
    ),
    unsafe_allow_html=True,
)

if qp_cross:
    partner = get_inbred(conn, qp_cross)
    if partner:
        pb = theme.badge(partner.get("protection_status") or "never-protected")
        if partner.get("pool"):
            pb += " " + theme.badge(partner["pool"])
        st.markdown(
            "<h3>Cross partner  {}  {}</h3>".format(partner["display_name"], pb),
            unsafe_allow_html=True,
        )
        if partner.get("pedigree_raw"):
            st.code(partner["pedigree_raw"], language=None)
        proot = build_ancestor_tree(conn, partner, max_depth=depth)
        render_zoomable_tree(proot, query_key="slug", page="4_Pedigree_Explorer", height=640)
        if st.button("Open {} as the focus".format(partner["display_name"])):
            st.session_state.ft_hist.append(focus_slug)
            st.query_params["slug"] = partner["slug"]
            st.query_params.pop("cross", None)
            st.rerun()

theme.disclaimer()
