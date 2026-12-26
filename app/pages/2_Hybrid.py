from __future__ import annotations

import html
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import require_conn
from cornpedia.hybrid_trials import BASES, ability_of, comparisons_of, on_file
from cornpedia.parent_roles import VERDICTS, infer_roles
from cornpedia.product_names import names_for, source_link
from cornpedia.queries import get_hybrid, get_inbred, hybrid_catalog
from cornpedia.viz.family_tree import build_ancestor_tree, render_zoomable_tree
from cornpedia.viz.measured import place

theme.apply("Hybrid · Cornpedia")
conn = require_conn()

qp = theme.query_hybrid()
rec = get_hybrid(conn, qp) if qp else None
if rec is None:
    # Never stand another hybrid in for one that was asked for.
    if qp:
        st.warning("No hybrid called {} is on file. Pick one below, or search by product name on the Hybrids page.".format(
            theme.plain(qp)))
    hy = hybrid_catalog(conn)
    names = hy["name"].tolist() if not hy.empty else []
    if not names:
        st.info("No hybrids in the database.")
        st.stop()
    pick = st.selectbox("Hybrid", names, index=None, placeholder="Choose a hybrid")
    if pick is None:
        st.stop()
    rec = get_hybrid(conn, hy.loc[hy["name"] == pick, "slug"].iloc[0])
if rec is None:
    st.error("Hybrid not found.")
    st.stop()

bits = []
if rec.get("patent_no"):
    bits.append(theme.badge("Patented"))
if rec.get("assignee"):
    bits.append(html.escape(rec["assignee"]))
st.markdown("<h1>{}</h1><p>{}</p>".format(html.escape(rec["name"]), " ".join(bits)), unsafe_allow_html=True)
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
told = [n for n, in conn.execute("SELECT line FROM hybrid_parents_found WHERE hybrid = ?", (rec["name"],))] if on_file(conn) else []
roles = infer_roles(conn, rec["id"])
known = roles["female"] is not None and len(told) < 2
p1.metric("Female (inferred)" if known else "Parent" if len(told) > 1 else "Parent written first", fem)
p2.metric("Male (inferred)" if known else "Parent" if len(told) > 1 else "Parent written second", male)
p3.metric("Patent", rec.get("patent_no") or "—")

if told:
    st.caption("The patent gives its parents only as internal numbers ({}). {} from its trials: the same trial results are printed in {} "
               "for a hybrid of that line.".format(
                   (rec.get("pedigree_raw") or "").replace(" / ", " and "),
                   "Both parents are known" if len(told) > 1 else "One of the two is known to be {}".format(told[0]),
                   "the patents of {}".format(" and ".join(told)) if len(told) > 1 else "that line's own patent"))
if len(told) < 2:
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
    gca = []
    for slug, name in ((rec.get("female_slug"), fem), (rec.get("male_slug"), male)):
        parent = get_inbred(conn, slug) if slug else None
        basis, placed = ability_of(conn, parent["id"]) if parent else (None, {})
        found = {r["name"]: r for rows in placed.values() for r in rows}
        if "Yield" in found:
            gca.append((name, basis, found))
    if gca:
        st.subheader("What each parent brings")
        for column, (name, basis, found) in zip(st.columns(2), gca):
            with column:
                grain, water = found["Yield"], found.get("Harvest moisture")
                st.metric("{}: yield GCA".format(name), "{:+.1f} bu/ac".format(grain["value"]))
                st.caption("{}{}. {}.".format(
                    place(grain),
                    "; harvest moisture {:+.1f} points".format(water["value"]) if water else "", BASES[basis][0]))
        st.caption("General combining ability (GCA): what a line adds to its hybrids beside the company's other lines of like maturity, pool and year.")
    printed = comparisons_of(conn, hybrid=rec["name"])
    if not printed.empty:
        with st.expander("This hybrid in patent trials, as printed"):
            theme.table(printed)
            st.caption("Hybrids with the same comparison number were grown side by side. Ratings run 1 to 9 with 9 best and heights "
                       "are in cm, whichever way the patent printed them.")

st.subheader("Parents' family trees")
depth = st.slider("Generations back", 2, 6, 4, key="hyb_depth")
cols = st.columns(2)
for col, slug, title in (
    (cols[0], rec.get("female_slug"), "{} · {}".format("Female" if known else "Parent" if len(told) > 1 else "Written first", fem)),
    (cols[1], rec.get("male_slug"), "{} · {}".format("Male" if known else "Parent" if len(told) > 1 else "Written second", male)),
):
    with col:
        st.caption(title)
        parent = get_inbred(conn, slug) if slug else None
        if parent:
            tree = build_ancestor_tree(conn, parent, max_depth=depth)
            render_zoomable_tree(tree, query_key="slug", height=520, page="/Dossier")
        else:
            st.info("No linked inbred for this parent.")
