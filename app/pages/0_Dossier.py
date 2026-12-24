from __future__ import annotations

import html
import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import cached_measured, require_conn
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
from cornpedia.viz.measured import hybrids_html, measured_html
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

badges = theme.badge(rec["protection_status"])
if rec.get("pool"):
    badges += " " + theme.badge(rec["pool"])
if rec.get("g2f_typed"):
    badges += " " + theme.badge("g2f")
if theme.is_iodent(rec):
    badges += " " + theme.badge("Iodent")
if rec.get("admixture") is not None:
    badges += " " + theme.admixture_chip(
        rec.get("pool"), rec.get("admixture"), rec.get("ss_frac"), rec.get("nss_frac")
    )
st.markdown(
    "<h1>{}</h1><p>{}</p>".format(html.escape(rec["display_name"]), badges),
    unsafe_allow_html=True,
)
st.caption(" · ".join(filter(None, [
    rec.get("heterotic_group"), rec.get("germplasm_origin"), rec.get("usage"),
    "RM {:g}".format(rec["maturity_rm"]) if rec.get("maturity_rm") else None,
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
d.metric("Relative maturity", "{:g}".format(rec["maturity_rm"]) if rec.get("maturity_rm") else "—")
if rec.get("admixture") is not None:
    opp = "NSS" if rec.get("pool") == "SS" else "SS" if rec.get("pool") == "NSS" else "opp"
    e.metric(
        "From the other side",
        "{:.0%} {}".format(float(rec["admixture"]), opp),
        help="Expected share of its ancestry from the other heterotic side, by pedigree.",
    )
else:
    e.metric("From the other side", "—", help="Needs a reconstructed founder path")

# Opening a new line always lands on Pedigree so the tree + metadata are visible.
if st.session_state.get("_dossier_slug") != rec["slug"]:
    st.session_state.dossier_panel = "Pedigree"
    st.session_state._dossier_slug = rec["slug"]

# Only the open panel runs.
panel = st.radio(
    "Section",
    ["Pedigree", "Measured traits", "Protection", "Progeny", "Hybrids", "G2F trials", "Founders"],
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
                if slug and st.button(label, key="par_{}_{}".format(rec["id"], slug), help=extra, width="stretch"):
                    st.query_params["slug"] = slug
                    st.rerun()
                elif not slug:
                    st.caption(label)
    tree = build_ancestor_tree(conn, rec, max_depth=depth)
    render_zoomable_tree(tree, query_key="slug", page="0_Dossier", height=640)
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
        st.markdown("**Inbred progeny ({:,})**".format(len(kids)))
        theme.table(kids)

elif panel == "Protection":
    prot = protection_for(conn, rec["id"])
    if prot.empty:
        st.info("No patent or PVP is on file here. For a company line, that is not proof that it is free to use.")
    else:
        theme.chart(protection_timeline(prot))
        theme.table(prot.drop(columns=["source_id", "source_row", "is_active", "abandoned"], errors="ignore"))

elif panel == "Progeny":
    prog = patented_progeny(conn, rec["id"])
    st.caption("{} patented direct progeny".format(len(prog)))
    theme.table(prog)
    st.download_button("Export progeny CSV", prog.to_csv(index=False), "{}_progeny.csv".format(rec["slug"]))

elif panel == "Hybrids":
    hy = hybrid_partners(conn, rec["id"])
    st.caption("{} hybrids on file".format(len(hy)))
    theme.table(hy)
    if not hy.empty and hy["partner"].notna().any():
        top_p = hy["partner"].value_counts().head(12).reset_index()
        top_p.columns = ["partner", "n"]
        fig = px.bar(top_p, x="n", y="partner", orientation="h", title="Most frequent other parents",
                     color_discrete_sequence=[theme.GOLD])
        fig.update_layout(height=360, yaxis=dict(title="", categoryorder="total ascending"), xaxis_title="hybrids")
        theme.chart(fig)
    st.download_button("Export hybrids CSV", hy.to_csv(index=False), "{}_hybrids.csv".format(rec["slug"]))

elif panel == "Measured traits":
    measured = cached_measured()
    profile, in_hybrids = measured.profile(rec["id"]), measured.in_hybrids(rec["id"])
    if not profile and not in_hybrids:
        st.info("No patent or certificate on file gives a usable measurement for this line.")
    if profile:
        st.markdown(measured_html(profile), unsafe_allow_html=True)
        st.caption(
            "The yellow dot is this line. The bar holds the middle 90% of lines on file and the tick is "
            "the median. In ratings, 9 is the most resistant. Lines were grown in different trials, "
            "so read small differences lightly."
        )
    if in_hybrids:
        st.subheader("Averages of its test hybrids")
        st.markdown(hybrids_html(in_hybrids), unsafe_allow_html=True)
        st.caption("Printed in its patent. Other patents used other trials, so these do not compare across lines.")
    tr = traits_for(conn, rec["id"])
    if not tr.empty:
        with st.expander("Every number read from its documents ({:,})".format(len(tr))):
            st.caption("Some belong to a check line or repeat across patents. Where they conflict, no value is shown above.")
            theme.table(tr)

elif panel == "G2F trials":
    summ = g2f_summary(conn, rec["id"])
    if not summ or not summ.get("n_plots"):
        st.info("No G2F hybrid plots linked to this line. Typed flag: {}.".format(
            "yes" if rec.get("g2f_typed") else "no"))
    else:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("G2F plots", int(summ["n_plots"] or 0))
        m2.metric("Mean yield", summ["mean_yield"] or "—", help="bu/ac across G2F environments")
        m3.metric("Mean moisture", summ["mean_moisture"] or "—")
        m4.metric("Years / locs", "{} / {}".format(int(summ["n_years"] or 0), int(summ["n_locs"] or 0)))
        plots = g2f_plots_for(conn, rec["id"])
        if not plots.empty and plots["yield_bu"].notna().any():
            fig = px.box(plots.dropna(subset=["yield_bu"]), x="year", y="yield_bu",
                         title="G2F grain yield by year", color_discrete_sequence=[theme.GOLD])
            fig.update_layout(height=340)
            theme.chart(fig)
        theme.table(plots, height=360)
        st.caption("Public G2F Maize G×E phenotypes.")

elif panel == "Founders":
    fs = founder_share(conn, rec["id"], method="pedigree_path")
    fs_deep_tab = founder_share(conn, rec["id"], method="deep_public")
    if fs.empty and fs_deep_tab.empty:
        st.info("No founder path reconstructed (missing pedigree links).")
    else:
        for shares, title, note in (
            (fs, "Near founders", "Stops at industry founders such as PHP02, PHG47 and PHW52."),
            (fs_deep_tab, "Public founders",
             "Walks on through the industry founders, so B14, Mo17 or Oh43 inside PHP02 shows up."),
        ):
            if shares.empty:
                continue
            st.markdown("**{}**".format(title))
            st.caption(note)
            st.markdown(theme.founder_bar(shares.to_dict("records")), unsafe_allow_html=True)
            theme.table(shares)

theme.disclaimer()
