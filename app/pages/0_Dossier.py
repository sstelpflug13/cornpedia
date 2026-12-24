from __future__ import annotations

import html
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.analysis.recommend import breeding_cards
from cornpedia.queries import (
    children_of,
    commercial_crosses,
    founder_share,
    get_inbred,
    g2f_plots_for,
    g2f_summary,
    hybrid_partners,
    inbred_catalog,
    patented_progeny,
    protection_for,
    traits_for,
    unique_parents,
)
from cornpedia.viz.family_tree import (
    build_ancestor_tree,
    partner_strip_html,
    render_zoomable_tree,
    tree_nodes,
)
from cornpedia.viz.timeline import protection_timeline

try:
    from app.dbconn import cached_catalog
except ImportError:
    def cached_catalog(hide_stubs=True, hide_g2f_context=True):
        return inbred_catalog(
            require_conn(), hide_stubs=hide_stubs, hide_g2f_context=hide_g2f_context
        )

theme.apply("Inbred · Cornpedia")
conn = require_conn()

names = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if names is None or names.empty:
    names = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
slug_of = dict(zip(names["display_name"], names["slug"]))
name_of = dict(zip(names["slug"], names["display_name"]))
labels = names["display_name"].tolist()

# URL slug is the source of truth — tree cards set ?slug= and must win
# over the selectbox widget. Look up the line directly (stubs included).
qp = theme.query_slug()
rec = get_inbred(conn, qp) if qp else None
if rec is None:
    fallback = slug_of.get("I294213") or slug_of.get("B73") or (labels and slug_of.get(labels[0]))
    rec = get_inbred(conn, fallback) if fallback else None
if rec is None:
    st.error("No inbreds in the catalog yet.")
    st.stop()

if rec["display_name"] in slug_of:
    st.session_state["dossier_line"] = rec["display_name"]
elif "dossier_line" not in st.session_state and labels:
    st.session_state["dossier_line"] = labels[0]


def _on_catalog_pick():
    name = st.session_state.get("dossier_line")
    slug = slug_of.get(name)
    if slug:
        st.query_params["slug"] = slug


choice = st.selectbox("Look up another line", labels, key="dossier_line", on_change=_on_catalog_pick)
if rec["display_name"] not in slug_of:
    st.caption("Showing **{}** (parent / stub — not in the main catalog picker).".format(rec["display_name"]))

if "dossier_trail" not in st.session_state:
    st.session_state.dossier_trail = []
trail = [s for s in st.session_state.dossier_trail if s != rec["slug"]]
trail.append(rec["slug"])
st.session_state.dossier_trail = trail[-8:]

crumbs = ['<a href="/" target="_self">Home</a>']
for slug in st.session_state.dossier_trail:
    label = html.escape(name_of.get(slug) or slug)
    if slug == rec["slug"]:
        crumbs.append('<span class="here">{}</span>'.format(label))
    else:
        crumbs.append('<a href="?slug={}">{}</a>'.format(html.escape(slug, quote=True), label))
st.markdown(
    '<div class="ft-crumb">' + ' <span class="sep">/</span> '.join(crumbs) + "</div>",
    unsafe_allow_html=True,
)

theme.kicker("inbred dossier  ·  {}".format(rec["slug"]))
badges = theme.badge(rec["protection_status"])
if rec.get("pool"):
    badges += " " + theme.badge(rec["pool"])
if rec.get("g2f_typed"):
    badges += " " + theme.badge("g2f")
if theme.is_iodent(rec):
    badges += " " + theme.badge("iodent = NSS")
if rec.get("admixture") is not None:
    badges += " " + theme.admixture_chip(
        rec.get("pool"), rec.get("admixture"), rec.get("ss_frac"), rec.get("nss_frac")
    )
st.markdown(
    "<h1>{}  {}</h1>".format(rec["display_name"], badges),
    unsafe_allow_html=True,
)
st.caption(" · ".join(filter(None, [
    rec.get("heterotic_group"), rec.get("germplasm_origin"), rec.get("usage"),
    "RM {}".format(rec["maturity_rm"]) if rec.get("maturity_rm") else None,
    rec.get("pedigree_raw"),
])))

a, b, c, d, e = st.columns(5)
a.metric(
    "Patented progeny", rec["n_patented_progeny"],
    help=theme.coverage_help(conn) + " Direct inbred children that themselves have a utility patent.",
)
b.metric("Patented descendants", rec["n_patented_descendants"], help="All deeper patented descendants")
c.metric(
        "Commercial hybrids",
        rec["n_commercial_hybrids"],
        help="{} of these hybrids carry a utility patent. G2F testers excluded.".format(rec.get("n_patented_hybrids") or 0),
    )
d.metric("Complementary partners", rec["n_hybrid_partners"])
if rec.get("admixture") is not None:
    opp = "NSS" if rec.get("pool") == "SS" else "SS" if rec.get("pool") == "NSS" else "opp"
    e.metric(
        "Opp. pool admixture",
        "{:.0%} {}".format(float(rec["admixture"]), opp),
        help="Expected nuclear fraction from the opposing heterotic pool. "
        "Walks through industry founders — PHP02 can contribute residual B14 (SS).",
    )
else:
    e.metric("Opp. pool admixture", "—", help="Needs a reconstructed founder path")

# Opening a new line always lands on Pedigree so the tree + metadata are visible.
if st.session_state.get("_dossier_slug") != rec["slug"]:
    st.session_state.dossier_panel = "Pedigree"
    st.session_state._dossier_slug = rec["slug"]

# Only the open panel runs — Recommend used to score on every click.
panel = st.radio(
    "Section",
    ["Pedigree", "Protection", "Progeny", "Hybrids", "Traits", "G2F", "Recommend", "Founders"],
    horizontal=True,
    label_visibility="collapsed",
    key="dossier_panel",
)

if panel == "Pedigree":
    immediates = unique_parents(conn, rec["id"])
    n_par = min(4, len(immediates)) if immediates else 0
    bar = st.columns([2.2, 1.1] + [1] * n_par) if n_par else st.columns([2.2, 1.1])
    with bar[0]:
        st.caption(
            "Scroll to zoom · drag to pan · click a card. "
            "PXXXX Selection = hybrid female as a direct parent "
            "(exceptions: P3737 = ½ PHG29 + ½ PHG47, P3751 = ½ PHP02 + ½ PHG47)."
        )
    with bar[1]:
        depth = st.slider("Generations", 2, 7, 5, key="dossier_depth")
    if immediates:
        for i, par in enumerate(immediates[:4]):
            label = par.get("display_name") or par.get("parent_name") or "?"
            slug = par.get("slug")
            extra = par.get("role") or ""
            if par.get("contribution") is not None:
                extra = "{} {:.0%}".format(extra, float(par["contribution"]))
            with bar[2 + i]:
                if slug and st.button(label, key="par_{}_{}".format(rec["id"], slug), help=extra, use_container_width=True):
                    st.query_params["slug"] = slug
                    st.rerun()
                elif not slug:
                    st.caption(label)
    tree = build_ancestor_tree(conn, rec, max_depth=depth)
    render_zoomable_tree(tree, query_key="slug", page="0_Dossier", height=820)
    jump = [n for n in tree_nodes(tree) if n.slug and n.slug != rec["slug"]]
    if jump:
        picks = ["— jump to a relative —"] + sorted({n.name + "  ·  " + n.slug for n in jump})
        go = st.selectbox(
            "Open another line from this tree",
            picks,
            key="dossier_jump_" + rec["slug"],
        )
        if go and go != picks[0]:
            jump_slug = go.rsplit("  ·  ", 1)[-1]
            if jump_slug != rec["slug"]:
                st.query_params["slug"] = jump_slug
                st.rerun()
    st.markdown("**Commercial hybrids · opposite pool**")
    crosses = commercial_crosses(conn, rec["id"])
    st.markdown(
        partner_strip_html(
            crosses.head(16).to_dict("records") if not crosses.empty else [],
            focus_slug=rec["slug"],
            link_key="slug",
            page="0_Dossier",
        ),
        unsafe_allow_html=True,
    )
    kids = children_of(conn, rec["id"])
    if not kids.empty:
        st.markdown("**Inbred progeny**")
        st.dataframe(kids, use_container_width=True, hide_index=True)

elif panel == "Protection":
    prot = protection_for(conn, rec["id"])
    st.plotly_chart(protection_timeline(prot), use_container_width=True)
    st.dataframe(prot.drop(columns=["id", "inbred_id", "hybrid_id"], errors="ignore"),
                 use_container_width=True, hide_index=True)

elif panel == "Progeny":
    prog = patented_progeny(conn, rec["id"])
    st.caption("{} patented direct progeny".format(len(prog)))
    st.dataframe(prog, use_container_width=True, hide_index=True)
    st.download_button("Export progeny CSV", prog.to_csv(index=False), "{}_progeny.csv".format(rec["slug"]))

elif panel == "Hybrids":
    hy = hybrid_partners(conn, rec["id"])
    st.caption("{} disclosed hybrid rows".format(len(hy)))
    st.dataframe(hy, use_container_width=True, hide_index=True)
    if not hy.empty and hy["partner"].notna().any():
        top_p = hy["partner"].value_counts().head(12).reset_index()
        top_p.columns = ["partner", "n"]
        fig = px.bar(top_p, x="n", y="partner", orientation="h", title="Most frequent other parents",
                     color_discrete_sequence=["#3EE0C5"])
        fig.update_layout(height=360)
        st.plotly_chart(fig, use_container_width=True)
    st.download_button("Export hybrids CSV", hy.to_csv(index=False), "{}_hybrids.csv".format(rec["slug"]))

elif panel == "Traits":
    tr = traits_for(conn, rec["id"])
    if tr.empty:
        st.info("No extracted quantitative traits yet. Fetch patents (`python scripts/fetch_patents.py`) and rebuild.")
    else:
        st.dataframe(tr, use_container_width=True, hide_index=True)
        num = tr.dropna(subset=["value_num"])
        if not num.empty:
            fig = px.bar(num, x="trait_name", y="value_num", color="category", title="Extracted measurements")
            fig.update_layout(xaxis_title="", yaxis_title="")
            st.plotly_chart(fig, use_container_width=True)

elif panel == "G2F":
    summ = g2f_summary(conn, rec["id"])
    if not summ or not summ.get("n_plots"):
        st.info("No G2F hybrid plots linked to this line. Typed flag: {}.".format(
            "yes" if rec.get("g2f_typed") else "no (H-matrix will use pedigree A only)"))
    else:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("G2F plots", int(summ["n_plots"] or 0))
        m2.metric("Mean yield", summ["mean_yield"] or "—", help="bu/ac across G2F environments")
        m3.metric("Mean moisture", summ["mean_moisture"] or "—")
        m4.metric("Years / locs", "{} / {}".format(int(summ["n_years"] or 0), int(summ["n_locs"] or 0)))
        plots = g2f_plots_for(conn, rec["id"])
        if not plots.empty and plots["yield_bu"].notna().any():
            fig = px.box(plots.dropna(subset=["yield_bu"]), x="year", y="yield_bu",
                         title="G2F grain yield by year", color_discrete_sequence=["#C6F54A"])
            fig.update_layout(height=340)
            st.plotly_chart(fig, use_container_width=True)
        st.dataframe(plots, use_container_width=True, hide_index=True, height=360)
        st.caption("Public G2F Maize G×E phenotypes. Predictions for ungenotyped partners use pedigree H = A.")

elif panel == "Recommend":
    st.caption(
        "Inspectable pair scorer. Relatives of patented winners weigh most. "
        "Proven = disclosed hybrid; speculative = cross-company with no exact hit."
    )
    cards = breeding_cards(conn, rec["id"], n_partners=5)
    if not cards:
        st.info("No opposite-pool candidates with enough pedigree or hybrid signal.")
    for card in cards:
        st.markdown(theme.pair_card_html(card), unsafe_allow_html=True)

elif panel == "Founders":
    fs = founder_share(conn, rec["id"], method="pedigree_path")
    fs_deep_tab = founder_share(conn, rec["id"], method="deep_public")
    if fs.empty and fs_deep_tab.empty:
        st.info("No founder path reconstructed (missing pedigree links).")
    else:
        if not fs.empty:
            fig = px.bar(
                fs, x="contribution", y="founder", orientation="h",
                title="Near founders (stops at PHP02, PHG47, PHW52, …)",
                color="founder", color_discrete_map=theme.FOUNDER_COLORS,
            )
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(fs, use_container_width=True, hide_index=True)
        if not fs_deep_tab.empty:
            st.caption(
                "Deep public walk continues through industry founders so residual "
                "B14 / Mo17 / Oh43 blood inside PHP02 etc. is visible."
            )
            figd = px.bar(
                fs_deep_tab, x="contribution", y="founder", orientation="h",
                title="Deep public founders (walks through PHP02 / PHG47)",
                color_discrete_sequence=["#3EE0C5"],
            )
            st.plotly_chart(figd, use_container_width=True)
            st.dataframe(fs_deep_tab, use_container_width=True, hide_index=True)

theme.disclaimer()
