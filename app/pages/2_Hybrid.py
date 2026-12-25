from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.hybrid_trials import comparisons_of, on_file, ranks_of
from cornpedia.parent_roles import VERDICTS, infer_roles
from cornpedia.product_names import names_for, source_link
from cornpedia.queries import get_hybrid, get_inbred, hybrid_catalog
from cornpedia.viz.family_tree import build_ancestor_tree, render_zoomable_tree
from cornpedia.viz.measured import ranks_html

theme.apply("Hybrid · Cornpedia")
conn = require_conn()

qp = theme.query_hybrid()
rec = get_hybrid(conn, qp) if qp else None
if rec is None:
    hy = hybrid_catalog(conn)
    names = hy["name"].tolist() if not hy.empty else []
    if not names:
        st.info("No hybrids in the database.")
        st.stop()
    pick = st.selectbox("Hybrid", names)
    rec = get_hybrid(conn, hy.loc[hy["name"] == pick, "slug"].iloc[0])
if rec is None:
    st.error("Hybrid not found.")
    st.stop()

bits = []
if rec.get("patent_no"):
    bits.append(theme.badge("Patented"))
if rec.get("assignee"):
    bits.append(rec["assignee"])
st.markdown("<h1>{}</h1><p>{}</p>".format(rec["name"], " ".join(bits)), unsafe_allow_html=True)
st.caption(" · ".join(filter(None, [
    rec.get("pedigree_raw"),
    rec.get("maturity_raw"),
    "issued {}".format(rec["issue_date"]) if rec.get("issue_date") else None,
    "expires {}".format(rec["expiration_date"]) if rec.get("expiration_date") else None,
    "full term ends {}{}".format(rec["term_ends"], " or earlier (terminal disclaimer)" if rec.get("disclaimed") else "")
    if rec.get("term_ends") and not rec.get("expiration_date") else None,
    rec.get("patent_no"),
])))
sold = {}
for r in names_for(rec["name"]):
    sold.setdefault(r["product"], []).append("[{}]({})".format(*source_link(r)))
if sold:
    st.markdown("**Sold or registered as** " + "; ".join(
        "{} ({})".format(product, ", ".join(links)) for product, links in sorted(sold.items())))
p1, p2, p3 = st.columns(3)
fem = rec.get("female_name") or "—"
male = rec.get("male_name") or "—"
roles = infer_roles(conn, rec["id"])
known = roles["female"] is not None
p1.metric("Female (inferred)" if known else "Parent written first", fem)
p2.metric("Male (inferred)" if known else "Parent written second", male)
p3.metric("Patent", rec.get("patent_no") or "—")

st.caption("Which parent is which: {}{}. This is worked out, not taken from a record: it uses the order they "
           "are written in, the side each takes in its other hybrids, and Stiff Stalk or Non-Stiff Stalk.".format(
               VERDICTS[roles["verdict"]].lower(),
               " ({})".format("; ".join(roles["reasons"])) if roles["reasons"] else ""))

b1, b2 = st.columns(2)
if rec.get("female_slug") and b1.button("Open {}".format(fem), width="stretch"):
    theme.open_inbred(rec["female_slug"])
if rec.get("male_slug") and b2.button("Open {}".format(male), width="stretch"):
    theme.open_inbred(rec["male_slug"])

if on_file(conn):
    placed, printed = ranks_of(conn, rec["name"]), comparisons_of(conn, hybrid=rec["name"])
    if placed or not printed.empty:
        st.subheader("In patent trials")
    if placed:
        st.markdown(ranks_html(placed), unsafe_allow_html=True)
        st.caption("Estimates against the company's other hybrids, worked out through the check hybrids their patents share. The dot is "
                   "this hybrid, the bar holds the middle 90% and the tick is the median. Later hybrids tend to yield more, so "
                   "read yield beside moisture.")
    if not printed.empty:
        with st.expander("The printed comparisons"):
            theme.table(printed)
            st.caption("Hybrids with the same comparison number were grown side by side. Ratings run 1 to 9 with 9 best and heights "
                       "are in cm, whichever way the patent printed them.")

st.subheader("Parents' family trees")
depth = st.slider("Generations back", 2, 6, 4, key="hyb_depth")
cols = st.columns(2)
for col, slug, title in (
    (cols[0], rec.get("female_slug"), "{} · {}".format("Female" if known else "Written first", fem)),
    (cols[1], rec.get("male_slug"), "{} · {}".format("Male" if known else "Written second", male)),
):
    with col:
        st.caption(title)
        parent = get_inbred(conn, slug) if slug else None
        if parent:
            tree = build_ancestor_tree(conn, parent, max_depth=depth)
            render_zoomable_tree(tree, query_key="slug", height=520)
        else:
            st.info("No linked inbred for this parent.")
