from __future__ import annotations

import html
import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import cached_families, cached_measured, cached_pool_mix, cached_trait_layers, require_conn
from cornpedia import maturity
from cornpedia.grin import accession
from cornpedia.patent_facts import SPLIT, facts_html, facts_of, inventor_names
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
)
from cornpedia.viz import colours
from cornpedia.viz.families import parents_html, passes_on_html, similar_html
from cornpedia.viz.family_tree import (
    GROUP_KEY,
    build_ancestor_tree,
    paint_trait,
    partner_strip_html,
    render_zoomable_tree,
    tree_nodes,
)
from cornpedia.hybrid_trials import BASES, ability_of, comparisons_of, hybrids_of_line, on_file
from cornpedia.viz.measured import ability_html, hybrids_html, measured_html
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

# URL slug is the source of truth — tree cards set ?slug= and must win
# over the selectbox widget. Look up the line directly (stubs included).
qp = theme.query_slug()
rec = get_inbred(conn, qp) if qp else None
if qp and rec is None:
    # Never stand another line in for one that was asked for.
    st.warning("No line called {} is on file. Try the search box above.".format(theme.plain(qp)))
    st.stop()
if rec is None:
    fallback = slug_of.get("I294213") or slug_of.get("B73") or next(iter(name_of), None)
    rec = get_inbred(conn, fallback) if fallback else None
if rec is None:
    st.error("No inbreds in the catalog yet.")
    st.stop()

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

badges = [theme.badge(rec["protection_status"])]
if theme.is_iodent(rec):
    badges.append(theme.badge("Iodent"))
elif rec.get("pool") in ("SS", "NSS"):
    badges.append(theme.badge(rec["pool"]))
if rec.get("g2f_typed"):
    badges.append(theme.badge("g2f"))
origin = " · ".join(html.escape(str(v)) for v in (rec.get("germplasm_origin"), rec.get("pedigree_raw")) if v)
if rec.get("germplasm_origin"):
    origin = theme.company_dot(rec["germplasm_origin"]) + origin
seed = accession(rec["display_name"])
head, photo = st.columns([4, 1], vertical_alignment="center") if seed else (st.container(), None)
head.markdown(
    '<h1>{}</h1><p class="muted">{}</p><p>{} &nbsp; <a href="/Card?slug={}" target="_self">One-page card</a></p>'.format(
        html.escape(rec["display_name"]), origin, " ".join(badges), html.escape(rec["slug"], quote=True)
    ),
    unsafe_allow_html=True,
)
if (rec.get("notes") or "").startswith("Source not verified"):
    head.caption(rec["notes"] + ". No public record on file confirms this yet.")
elif (rec.get("notes") or "").startswith("Pool "):
    head.caption(rec["notes"])
if rec.get("other_id") and rec["other_id"] != rec["display_name"]:
    head.caption("Also known as " + rec["other_id"])
if photo:
    photo.markdown(theme.ear_photo(seed), unsafe_allow_html=True)

a, b, c, d, e = st.columns(5)
a.metric(
    "Patented progeny", rec["n_patented_progeny"],
    help="Lines bred directly from this one that have their own utility patent. " + theme.coverage_help(conn),
)
b.metric("Patented descendants", rec["n_patented_descendants"], help="All deeper patented descendants")
named = rec["n_commercial_hybrids"] - rec["n_patented_hybrids"]
c.metric(
    "Patented hybrids", rec["n_patented_hybrids"],
    help="Hybrids with their own utility patent that name this line as a parent. Some older Pioneer patents "
         "name the parents only by an internal code, so those hybrids cannot be counted. G2F test crosses are left out.",
)
if named:
    c.caption("and {:,} more named without a patent".format(named))
d.metric("Relative maturity", maturity.short(rec), help=maturity.explain(rec))
if maturity.approximate(rec):
    d.caption(maturity.best(rec)[1])
mix = cached_pool_mix().makeup(rec["id"])
if mix and mix.unknown < 0.995:
    e.metric(
        "From the other pool",
        "{:.0%} {}".format(mix.opposing, "NSS" if rec["pool"] == "SS" else "SS"),
        help="Expected share of its pedigree from the opposing heterotic pool. Undisclosed parents are not counted as zero.",
    )
    if mix.unknown >= 0.005:
        e.caption("{:.0%} not recorded".format(mix.unknown))
else:
    e.metric("From the other pool", "—", help="No ancestor with a known pool is on file.")

patents = facts_of(conn, [rec["id"]]).get(rec["id"], [])
if patents:
    st.markdown(facts_html(patents), unsafe_allow_html=True)

# Opening a new line always lands on Pedigree so the tree + metadata are visible.
if st.session_state.get("_dossier_slug") != rec["slug"]:
    st.session_state.dossier_panel = "Pedigree"
    st.session_state._dossier_slug = rec["slug"]

# Only the open panel runs.
panel = st.radio(
    "Section",
    ["Pedigree", "Measured traits", "Protection", "Progeny", "Hybrids and GCA", "G2F trials", "Founders"],
    horizontal=True,
    label_visibility="collapsed",
    key="dossier_panel",
)

if panel == "Pedigree":
    pick, reach = st.columns([2, 1])
    depth = reach.slider("Generations", 2, 7, 4, key="dossier_depth")
    tree = build_ancestor_tree(conn, rec, max_depth=depth)
    ids = {n.id for n in tree_nodes(tree) if n.role != "more"}
    # One value colours nothing, so a trait is offered from two lines up.
    offered = {t["key"]: t for t in cached_trait_layers() if len(ids & t["values"].keys()) > 1}
    shown = pick.selectbox(
        "Show on the tree", ["group", *offered], key="dossier_trait_" + rec["slug"],
        format_func=lambda k: "Heterotic group" if k == "group" else "{} ({} of {} lines)".format(
            offered[k]["name"], len(ids & offered[k]["values"].keys()), len(ids)),
    )
    key = GROUP_KEY
    if shown in offered:
        t = offered[shown]
        key = paint_trait(tree, t["name"], t["unit"], t["values"], t["steps"], t["whole"])
    render_zoomable_tree(tree, query_key="slug", height=640, key=key)
    st.markdown("**Hybrid partners from the other side**")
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
        if prot["terminal_disclaimer"].any():
            st.caption(
                "The owner disclaimed part of the term of US {}, so it can end before the date shown.".format(
                    ", US ".join(prot.loc[prot["terminal_disclaimer"] == 1, "number"].astype(str)))
            )
        prot["inventors"] = prot["inventors"].map(lambda raw: SPLIT.join(inventor_names(raw)) or None)
        theme.table(prot.drop(columns=["source_id", "source_row", "is_active", "abandoned", "terminal_disclaimer"], errors="ignore"))

elif panel == "Progeny":
    prog = patented_progeny(conn, rec["id"])
    st.caption("{} patented direct progeny".format(len(prog)))
    theme.table(prog)
    passed = cached_families().passes_on(rec["id"])
    if passed:
        st.subheader("What it passes on")
        st.markdown(passes_on_html(passed), unsafe_allow_html=True)
        st.caption(
            "How far its progeny, patented or not, sit from other lines of the same company and pool filed in the "
            "same five years. The other parent also plays a part, and trials differ, so this is a tendency, not a "
            "breeding value. Ear height, tassel branches and kernel weight are left out: they did not repeat from "
            "one half of a parent's progeny to the other."
        )
    st.download_button("Export progeny CSV", prog.to_csv(index=False), "{}_progeny.csv".format(rec["slug"]))

elif panel == "Hybrids and GCA":
    line = rec["display_name"]
    basis, placed = ability_of(conn, rec["id"]) if on_file(conn) else (None, {})
    st.subheader("General combining ability")
    if placed:
        family = next(iter(placed.values()))[0]["family"]
        st.caption(
            "What {} adds to its hybrids beside {}'s other lines of like maturity, pool and year. The yellow dot is this line, the bar "
            "holds the middle 90% of those lines and the tick is their middle. {}".format(line, family, BASES[basis][1]))
        st.markdown(ability_html(placed), unsafe_allow_html=True)
        st.page_link("pages/14_Combining_Ability.py", label="See every line ranked")
    ability = cached_measured().combining_ability(rec["id"])
    if ability:
        st.markdown(hybrids_html(ability, signed=True), unsafe_allow_html=True)
        st.caption(
            "How the line's hybrids did against the check hybrids in its own patent, averaged over tests. "
            "The patents say a plus is an advantage for every trait, which for moisture suggests drier grain. "
            "Each patent used its own checks, so do not rank lines by this."
        )
    if not placed and not ability:
        st.caption("Not known for {}. It takes a maturity on file and trials of the line's hybrids beside other hybrids.".format(line))
    trialled = hybrids_of_line(conn, line) if on_file(conn) else None
    if trialled is not None and not trialled.empty:
        st.subheader("Its hybrids in patent trials")
        theme.table(trialled.rename(columns={
            "yield": "yield (bu/ac)", "moisture": "moisture (points)", "test_weight": "test weight (lb/bu)", "plant_height": "plant height (cm)"}))
        st.caption("Each number is the hybrid less the hybrids grown beside it, averaged over its comparisons. A patent shows its own hybrid "
                   "beside checks the company chose, so a plus is usual.")
        printed = comparisons_of(conn, line=line)
        if not printed.empty:
            with st.expander("As printed in the patent of {}".format(line)):
                theme.table(printed.drop(columns="patent"))
                st.caption("Hybrids with the same comparison number were grown side by side. Ratings run 1 to 9 with 9 best and heights are in cm.")
    in_hybrids = cached_measured().in_hybrids(rec["id"])
    if in_hybrids:
        with st.expander("Averages of its test hybrids"):
            st.markdown(hybrids_html(in_hybrids), unsafe_allow_html=True)
            st.caption("Printed in its patent. Other patents used other trials, so these do not compare across lines.")
    st.subheader("Hybrids on file")
    hy = hybrid_partners(conn, rec["id"])
    patented = int(hy["patent_no"].fillna("").ne("").sum())
    st.caption("{:,} patented hybrids{}".format(
        patented, ", then {:,} more named without a patent on file".format(len(hy) - patented) if len(hy) > patented else ""))
    theme.table(hy)
    if not hy.empty and hy["partner"].notna().any():
        top_p = hy["partner"].value_counts().head(12).reset_index()
        top_p.columns = ["partner", "n"]
        side = dict(conn.execute("SELECT display_name, pool FROM inbreds WHERE pool IN ('SS', 'NSS')").fetchall())
        names = {"SS": "Stiff Stalk", "NSS": "Non-Stiff Stalk"}
        top_p["side"] = [names.get(side.get(p), "Not placed") for p in top_p["partner"]]
        fig = px.bar(top_p, x="n", y="partner", orientation="h", title="Most frequent other parents", color="side",
                     color_discrete_map={"Stiff Stalk": colours.SS, "Non-Stiff Stalk": colours.NSS,
                                         "Not placed": colours.UNPLACED})
        fig.update_layout(height=360, legend_title="", yaxis=dict(title="", categoryorder="total ascending"), xaxis_title="hybrids")
        theme.chart(fig)
    st.download_button("Export hybrids CSV", hy.to_csv(index=False), "{}_hybrids.csv".format(rec["slug"]))

elif panel == "Measured traits":
    measured = cached_measured()
    profile = measured.profile(rec["id"])
    if not profile:
        st.info("No patent or certificate on file gives a usable measurement for this line.")
    if profile:
        st.markdown(measured_html(profile), unsafe_allow_html=True)
        st.caption(
            "The yellow dot is this line. The bar holds the middle 90% of lines on file and the tick is "
            "the median. In ratings, 9 is the most resistant. Lines were grown in different trials, "
            "so read small differences lightly. Where the line's patent and certificate disagree, the second "
            "value is printed underneath and never averaged in."
            + (" GDU are counted from emergence. Where a document counts from planting, 147 comes off and the printed "
               "number is given underneath." if "Flowering" in profile else "")
        )
    families = cached_families()
    beside = families.beside_parents(rec["id"])
    if beside:
        line = families.lines[rec["id"]]
        st.subheader("Beside its parents")
        st.markdown(parents_html(line, families.lines[line["female_parent_id"]],
                                 families.lines[line["male_parent_id"]], beside), unsafe_allow_html=True)
        st.caption("The three were usually grown in different trials, so even a value well outside both parents may be the trial and not the genes.")
    if families.can_match(rec["id"]):
        st.subheader("Lines like this one")
        free_only = st.toggle("Only lines whose protection has ended", value=True, key="similar_free")
        alike = families.similar(rec["id"], free_only=free_only)
        if alike:
            st.markdown(similar_html(alike, theme.badge), unsafe_allow_html=True)
            st.caption(
                "Same pool, within 5 days of maturity, and nearest in the plant and ear measurements both lines have on "
                "file. The widest gap is the other line against this one. Alike in these traits does not mean alike in yield or in genes. Check a patent before using a line."
            )
        else:
            st.caption("No {}line on file is a near match. Few older lines have their measurements on file yet.".format(
                "unprotected " if free_only else ""))
    tr = traits_for(conn, rec["id"])
    if not tr.empty:
        with st.expander("Every number read from its documents ({:,})".format(len(tr))):
            st.caption("Some belong to a check line or repeat across patents. Where they conflict, no value is shown above. "
                       "The environment column says why a number is left out of the ranking.")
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
                         title="G2F grain yield by year", color_discrete_sequence=[colours.POOL_COLOUR.get(rec.get("pool"), colours.UNPLACED)])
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
